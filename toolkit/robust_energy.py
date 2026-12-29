"""Steadier idle baseline for the energy numbers (applied when results are analysed; raw CSV columns are kept).

Each run measures idle power for 10 s just before it. Short bursts from Windows services during those 10 s make
that idle value too high, so too much is subtracted and J/token comes out too low (pilot of 3 Dec 2026: J/token
fell as the run's idle reading rose, r = -0.54). The total energy of the same runs varied only 4.5 % (median CV).

The reference idle of a run is therefore the LOWEST idle reading among the 9 runs around it in time (the quiet
floor of the laptop at that time of day), and
    energy_dyn_J = energy_pkg_J - idle_ref_W * test_time_s,   J_per_token = energy_dyn_J / tokens_total.
In the pilot this halved the repeat-to-repeat noise (median CV 9.5 % -> 5.2 %). The per-run values are kept as
J_per_token_runidle; J_per_token_total (no idle subtracted) is added for reporting both.
"""
import pandas as pd

WINDOW = 9


def apply(df):
    if "idle_ref_W" in df.columns or not {"idle_power_W", "energy_pkg_J", "test_time_s", "tokens_total"} <= set(df.columns):
        return df
    df = df.copy()
    num = lambda c: pd.to_numeric(df[c], errors="coerce")
    for c in ("idle_power_W", "energy_pkg_J", "test_time_s", "tokens_total", "J_per_token", "energy_dyn_J"):
        if c in df.columns:
            df[c] = num(c)
    df["_order"] = range(len(df))
    order = df.sort_values("timestamp", kind="stable").index if "timestamp" in df.columns else df.index
    idle = df.loc[order, "idle_power_W"]
    df.loc[order, "idle_ref_W"] = idle.rolling(WINDOW, center=True, min_periods=1).min().values
    df["J_per_token_runidle"] = df.get("J_per_token")
    df["energy_dyn_runidle_J"] = df.get("energy_dyn_J")
    df["energy_dyn_J"] = df["energy_pkg_J"] - df["idle_ref_W"] * df["test_time_s"]
    df["J_per_token"] = df["energy_dyn_J"] / df["tokens_total"]
    df["J_per_token_total"] = df["energy_pkg_J"] / df["tokens_total"]
    return df.sort_values("_order").drop(columns="_order")


def read(paths):
    """Read one or more result CSVs (each a separate measurement session) with the steadier idle baseline."""
    if isinstance(paths, str):
        paths = [paths]
    return pd.concat([apply(pd.read_csv(p)) for p in paths], ignore_index=True)
