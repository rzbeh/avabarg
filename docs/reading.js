// Shared by the browser and the Python runner. No network or DOM access.
const small = 'صفر یک دو سه چهار پنج شش هفت هشت نه ده یازده دوازده سیزده چهارده پانزده شانزده هفده هجده نوزده'.split(' ');
const tens = '۰ ۱۰ بیست سی چهل پنجاه شصت هفتاد هشتاد نود'.split(' ');
const hundreds = '۰ صد دویست سیصد چهارصد پانصد ششصد هفتصد هشتصد نهصد'.split(' ');
const scales = ['', 'هزار', 'میلیون', 'میلیارد', 'تریلیون'];
const months = 'فروردین اردیبهشت خرداد تیر مرداد شهریور مهر آبان آذر دی بهمن اسفند'.split(' ');
const gregorian = 'ژانویه فوریه مارس آوریل مه ژوئن ژوئیه اوت سپتامبر اکتبر نوامبر دسامبر'.split(' ');
const digits = s => [...s].map(d => small[+d]).join(' ');
function cardinal(n) {
  if (n < 20) return small[n];
  if (n < 100) return tens[Math.floor(n / 10)] + (n % 10 ? ' و ' + small[n % 10] : '');
  if (n < 1000) return hundreds[Math.floor(n / 100)] + (n % 100 ? ' و ' + cardinal(n % 100) : '');
  const parts = [];
  for (let i = 0; n; i++, n = Math.floor(n / 1000)) {
    const group = n % 1000;
    if (group) parts.unshift((i === 1 && group === 1 ? '' : cardinal(group) + ' ') + scales[i]);
  }
  return parts.join(' و ').trim();
}
function ordinal(d) {
  if (d === 1) return 'اول';
  if (d === 30) return 'سی‌ام';
  return cardinal(d).replace(/سه$/, 'سو') + 'م';
}
function date(y,m,d) {
  const names = y >= 1700 ? gregorian : months;
  const max = y >= 1700 ? [31, y%4===0 && (y%100!==0 || y%400===0) ? 29 : 28,31,30,31,30,31,31,30,31,30,31][m-1]
    : m < 7 ? 31 : 30;
  if (!names[m-1] || d < 1 || d > max) throw Error('تاریخ را بررسی کنید یا آن را با حروف بنویسید.');
  return ' ' + ordinal(d) + ' ' + names[m-1] + ' سال ' + cardinal(y) + ' ';
}
export function normalize(input) {
  let s = input.normalize('NFKC').replace(/[۰-۹٠-٩]/g, d => String(d.charCodeAt(0) & 15))
    .replace(/[يى]/g,'ی').replace(/ك/g,'ک').replace(/[ةۀہ]/g,'ه').replace(/[ـ\u064B-\u065F\u200e\u200f]/g,'')
    .replace(/‌+/g,'‌').replace(/(?<![آ-ی])‌|‌(?![آ-ی])/g,'')
    .replace(/٫/g,'.').replace(/(\d)[,٬](?=\d{3}(?!\d))/g,'$1')
    .replace(/\b(\d{4})[./-](\d{1,2})[./-](\d{1,2})\b/g, (_,y,m,d) => date(+y,+m,+d))
    .replace(/\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b/g, (_,d,m,y) => date(+y,+m,+d))
    .replace(/\b(\d{1,2}):(\d{2})(?::(\d{2}))?\b/g, (_,h,m,sec) => {
      if (+h>23 || +m>59 || +sec>59) throw Error('زمان واردشده معتبر نیست.');
      return ' '+cardinal(+h) + (+m ? ' و '+cardinal(+m)+' دقیقه' : '') + (+sec ? ' و '+cardinal(+sec)+' ثانیه' : '')+' ';
    })
    .replace(/(\d)[–-](?=\d)/g,'$1 تا ').replace(/[−-](?=\d)/g,' منفی ').replace(/[٪%]/g,' درصد ').replace(/\+/g,' به علاوه ')
    .replace(/\d+(?:\.\d+)?/g, num => {
      const [whole, frac] = num.split('.');
      const base = /^0\d/.test(whole) || whole.length > 15 ? digits(whole) : cardinal(+whole);
      return ' ' + base + (frac ? ' ممیز ' + (/^0/.test(frac) || frac.length>3 ? digits(frac) : cardinal(+frac)) : '') + ' ';
    })
    .replace(/[\r\n]+/g,'\n').replace(/([^.!؟?\s]) *\n/g,'$1. ').replace(/\s+/g,' ')
    .replace(/\s+([،؛,.:!?؟])/g,'$1').trim();
  if (/[^\u0621-\u063a\u0641-\u064aآا‌پچژگکیئؤء\s.,،:؛!?؟؛…«»()\-—–]/u.test(s))
    throw Error('واژه‌های غیرفارسی و نشانه‌های ویژه را به فارسی بنویسید.');
  if (!/[\u0621-\u063a\u0641-\u064aپچژگکی]/.test(s)) throw Error('متن فارسی را وارد کنید.');
  if (s.length > 2600) throw Error('متن پس از تبدیل اعداد خیلی طولانی است. لطفاً آن را کوتاه کنید.');
  return s;
}

// The G2P network does not retain punctuation. Save boundaries before inference.
export function phrases(text) {
  const groups = [];
  for (const match of text.matchAll(/([^.,،:؛!?؟…—–\-]+)([.,،:؛!?؟…—–\-]*)/g)) {
    const words = match[1].replace(/[«»()]/g,' ').trim().split(/\s+/).filter(Boolean);
    if (!words.length) continue;
    const gap = /[.!؟?…]/.test(match[2]) ? 0.34 : 0.16;
    const last = groups[groups.length-1];
    if (last && last.gap < 0.3 && (last.words.length < 3 || words.length < 3) && last.words.length + words.length <= 16) {
      last.words.push(...words);
      last.gap = gap;
      continue;
    }
    if (words.some(w => w.length > 40)) throw Error('بین واژه‌ها فاصله بگذارید.');
    while (words.length) {
      let n = Math.ceil(words.length / Math.ceil(words.length/14));
      while (words.slice(0,n).join(' ').length > 100) n--;
      const part = words.splice(0,n);
      groups.push({words:part,gap:words.length ? 0.08 : gap});
    }
  }
  if (!groups.length) throw Error('متن فارسی را وارد کنید.');
  return groups;
}
export function convert(raw) {
  const map = {'/':'a',a:'A','@':'?','$':'S',c:'C'};
  return raw.trim().replace(/[/a@$c]/g, ch => map[ch]).split(/\s+/);
}
export function dictionary(source) {
  const result = Object.create(null);
  for (const line of source.split('\n').map(x=>x.trim()).filter(Boolean)) {
    const m = line.match(/^([آ-ی‌]+)\s*=\s*([eaAinrmd?otbyhskuSlzvxgqfjCp;-]{1,40})$/);
    if (!m) throw Error('هر تلفظ را در یک سطر بنویسید، مانند هوشا=huSA');
    result[m[1]] = m[2];
  }
  return result;
}
export function restore(words, phones, lexicon) {
  if (words.length !== phones.length) throw Error('تعداد واژه‌ها در آوانویسی تغییر کرد. متن را به جمله‌های کوتاه‌تر تقسیم کنید.');
  return phones.map((p,i) => lexicon[words[i]] ? lexicon[words[i]] + (p.endsWith('e1') ? 'e1' : '') : p);
}
// Dynamic programming balances the entire utterance. Penalize mid-ezafe cuts,
// orphaned light verbs and tiny tails. Never truncate text to fit the decoder.
export function plan(phones, counts, gap) {
  const n = phones.length, best = Array(n+1).fill(Infinity), end = [];
  best[n] = 0;
  for (let i=n-1;i>=0;i--) {
    let size=0;
    for (let j=i+1;j<=n;j++) {
      size += counts[j-1];
      if (size > 18) break;
      const split = j<n && (phones[j-1].endsWith('1') || /^(rA|\?ast|Sod|kard|miSavad|bud)$/.test(phones[j]));
      const cost = best[j] + 15 + Math.pow((size-13)/3,2) + (split ? 36 : 0) + (j-i<3 ? 18 : 0);
      if (cost < best[i]) { best[i]=cost; end[i]=j; }
    }
  }
  if (!isFinite(best[0])) throw Error('یک واژه بیش از حد طولانی است.');
  const units=[];
  for (let i=0;i<n;i=end[i]) {
    units.push({text:phones.slice(i,end[i]).join(' ').replace(/1/g,''), gap:end[i]===n ? gap : 0.075});
  }
  return units;
}
