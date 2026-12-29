import json, pandas as pd
from common import *
SIZE = {("qwen3-0.6b","Q4_K_M"):396705472, ("llama3.2-1b","Q4_K_M"):807694368, ("llama3.2-1b","Q5_K_M"):911503392,
        ("llama3.2-1b","Q8_0"):1321082528, ("gemma3-1b","Q4_K_M"):806058272, ("qwen3-1.7b","Q4_K_M"):1107409472,
        ("qwen3-1.7b","Q5_K_M"):1257880128, ("qwen3-1.7b","Q8_0"):1834426944, ("llama3.2-3b","Q4_K_M"):2019377600,
        ("qwen3-4b","Q4_K_M"):2497280256, ("gemma3-4b","Q4_K_M"):2489894016}
d = load("min"); c = cells(d); c = c[c.phase == "decode"].copy()
c["GBs"] = [SIZE[(m, q)] / 1e9 * t for m, q, t in zip(c.model, c.quant, c.tps)]
p = c.pivot_table(index=["model", "quant"], columns="cfg", values="GBs")
print(p.round(1).to_string()); print("\nmedian GB/s per cfg\n", p.median().round(2).to_string())
print("\nP-4 GB/s by size\n", p["P-4"].round(1).to_string())
json.dump({"size_GB": {f"{m}|{q}": round(s/1e9, 3) for (m, q), s in SIZE.items()}, "median_GBs": p.median().round(2).to_dict(),
           "P4_GBs": {f"{m}|{q}": round(v, 2) for (m, q), v in p["P-4"].items()},
           "def12_GBs": {f"{m}|{q}": round(v, 2) for (m, q), v in p["default-12"].items()}}, open("bandwidth.json", "w"), indent=1)
