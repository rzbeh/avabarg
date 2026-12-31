-- Single Redis primary. No client-supplied timestamps or raw bearer tokens.
-- ARGV: operation, job digest, max in flight, lease seconds, payload ...
local op, id, limit, lease = ARGV[1], ARGV[2], tonumber(ARGV[3]), tonumber(ARGV[4])
local root = KEYS[1]
local waiting, running, expiry, totals = root..'waiting', root..'running', root..'expiry', root..'totals'
local tm = redis.call('TIME')
local now = tonumber(tm[1]) + tonumber(tm[2])/1000000
local function key(j) return root..'job:'..j end
local function count(k) redis.call('HINCRBY',totals,k,1) end
local function release(j)
    redis.call('ZREM',waiting,j)
    redis.call('ZREM',running,j)
    redis.call('ZREM',expiry,j)
end
local function finish(j, state, report, output)
    local k=key(j)
    release(j)
    redis.call('HDEL',k,'input','owner')
    redis.call('HSET',k,'state',state,'report',report,'progress','100')
    if state == 'done' then redis.call('HSET',k,'output',output) end
    redis.call('EXPIRE',k,600)
    count(state)
end
if op == 'drop' then
    release(id)
    if redis.call('DEL',key(id)) == 1 then count('deleted') end
    return 1
end
if op == 'submit' or op == 'claim' then
    for _,j in ipairs(redis.call('ZRANGEBYSCORE',expiry,'-inf',now)) do
        release(j)
        redis.call('DEL',key(j))
        count('expired')
    end
    for _,j in ipairs(redis.call('ZRANGEBYSCORE',running,'-inf',now)) do
        redis.call('ZREM',running,j)
        local tries = tonumber(redis.call('HGET',key(j),'tries'))
        if not tries then
            release(j)
        elseif tries >= 2 then
            finish(j,'failed','{"error":"worker_lost"}','')
        else
            redis.call('HDEL',key(j),'owner')
            redis.call('HSET',key(j),'state','queued','progress','0')
            redis.call('ZADD',waiting,redis.call('INCR',root..'serial'),j)
            count('recovered')
        end
    end
end
if op == 'submit' then
    local k=key(id)
    local prior=redis.call('HGET',k,'digest')
    if prior then
        if prior ~= ARGV[5] then return 'conflict' end
        count('duplicate')
        return 'duplicate'
    end
    if redis.call('ZCARD',expiry) >= limit then count('rejected') return 'full' end
    -- Limit new jobs per peer per minute. Replays of the same job are free.
    local peer=root..'rate:'..ARGV[8]
    local num=redis.call('INCR',peer)
    if num==1 then redis.call('EXPIRE',peer,60) end
    if num>tonumber(ARGV[9]) then count('throttled') return 'throttled' end
    redis.call('HSET',k,'digest',ARGV[5],'mode',ARGV[6],'input',ARGV[7],
               'state','queued','progress','0','tries','0')
    redis.call('EXPIRE',k,1500)
    redis.call('ZADD',expiry,now+1500,id)
    redis.call('ZADD',waiting,redis.call('INCR',root..'serial'),id)
    count('submitted')
    return 'accepted'
end
if op=='claim' then
    local first=redis.call('ZPOPMIN',waiting)
    if #first==0 then return nil end
    id=first[1]
    local k=key(id)
    local input=redis.call('HGET',k,'input')
    if not input then release(id) return nil end
    redis.call('HINCRBY',k,'tries',1)
    redis.call('HSET',k,'owner',ARGV[5],'state','transcribing')
    redis.call('ZADD',running,now+lease,id)
    count('claimed')
    return {id,redis.call('HGET',k,'mode'),input}
end
-- Every write requires a live lease. A restarted job has a different owner.
local k=key(id)
if redis.call('HGET',k,'owner') ~= ARGV[5] or
   tonumber(redis.call('ZSCORE',running,id) or '0') <= now then return 0 end
if op=='touch' then
    redis.call('ZADD',running,now+lease,id)
    if ARGV[6] then redis.call('HSET',k,'state',ARGV[6],'progress',ARGV[7]) end
elseif op=='finish' then
    finish(id,ARGV[6],ARGV[7],ARGV[8])
end
return 1
