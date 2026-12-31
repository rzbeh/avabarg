"""Run the exact same text frontend as the web app, without Node or a browser."""
import json
from pathlib import Path

import quickjs


class Frontend:
    def __init__(self):
        self.vm = quickjs.Context()
        script = Path(__file__).resolve().parents[1] / 'docs' / 'reading.js'
        self.vm.eval(script.read_text(encoding="utf-8").replace("export function", "function"))

    def call(self, name, *args):
        if name not in {"normalize", "phrases", "plan", "dictionary", "convert", "restore"}:
            raise ValueError(name)
        params = [self.vm.parse_json(json.dumps(item)) for item in args]
        result = self.vm.get(name)(*params)
        return json.loads(result.json()) if isinstance(result, quickjs.Object) else result
