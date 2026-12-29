"""Detect which logical CPUs are P-cores and which are E-cores on an Intel hybrid CPU (Linux).

On hybrid Intel chips (12th gen and later) Linux lists them directly:
    /sys/devices/cpu_core/cpus  -> P-core logical CPUs, e.g. "0-3"
    /sys/devices/cpu_atom/cpus  -> E-core logical CPUs, e.g. "4-11"
If those files are missing, we fall back to grouping CPUs by their maximum frequency.

Set ECOINFER_SYSFS to a folder that mimics /sys to test without real hardware.
"""
import os

SYSFS = os.environ.get("ECOINFER_SYSFS", "/sys")


def _read(path, default=None):
    try:
        with open(os.path.join(SYSFS, path.lstrip("/"))) as f:
            return f.read().strip()
    except OSError:
        return default


def parse_cpu_list(text):
    """'0-3,8,10-11' -> [0, 1, 2, 3, 8, 10, 11]"""
    cpus = []
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-")
            cpus.extend(range(int(a), int(b) + 1))
        else:
            cpus.append(int(part))
    return sorted(set(cpus))


def to_cpu_list(cpus):
    """[0, 1, 2, 3, 8] -> '0-3,8' (the format taskset accepts)"""
    cpus = sorted(set(cpus))
    out, start = [], None
    for i, c in enumerate(cpus):
        if start is None:
            start = c
        if i == len(cpus) - 1 or cpus[i + 1] != c + 1:
            out.append(f"{start}-{c}" if c != start else f"{c}")
            start = None
    return ",".join(out)


def all_online_cpus():
    return parse_cpu_list(_read("/devices/system/cpu/online", "0"))


def parse_windows_cores(buf):
    """Parse a GetLogicalProcessorInformationEx(RelationProcessorCore) buffer.
    Each record: Relationship(4) Size(4) Flags(1) EfficiencyClass(1) Reserved(20) GroupCount(2)
    then GROUP_AFFINITY entries: Mask(8) Group(2) Reserved(6). Higher EfficiencyClass = faster core (P-core).
    Returns a list of (efficiency_class, [logical CPUs of this physical core]) for processor group 0."""
    import struct
    cores, off = [], 0
    while off + 32 <= len(buf):
        rel, size = struct.unpack_from("<II", buf, off)
        if size == 0:
            break
        if rel == 0:   # RelationProcessorCore
            eff = buf[off + 9]
            group_count = struct.unpack_from("<H", buf, off + 30)[0]
            cpus = []
            for g in range(group_count):
                mask, group = struct.unpack_from("<QH", buf, off + 32 + 16 * g)
                if group == 0:
                    cpus += [i for i in range(64) if mask >> i & 1]
            cores.append((eff, sorted(cpus)))
        off += size
    return cores


def detect_windows():
    import ctypes
    k32 = ctypes.windll.kernel32
    length = ctypes.c_ulong(0)
    k32.GetLogicalProcessorInformationEx(0, None, ctypes.byref(length))
    buf = ctypes.create_string_buffer(length.value)
    if not k32.GetLogicalProcessorInformationEx(0, buf, ctypes.byref(length)):
        raise OSError("GetLogicalProcessorInformationEx failed")
    return topo_from_cores(parse_windows_cores(buf.raw[:length.value]), "Windows EfficiencyClass")


def topo_from_cores(cores, method):
    classes = sorted({eff for eff, _ in cores})
    if len(classes) < 2:
        allc = sorted(c for _, cp in cores for c in cp)
        return {"P": allc, "E": [], "P1T": sorted(cp[0] for _, cp in cores), "all": allc,
                "method": method + " (not hybrid: one core type)"}
    top = classes[-1]
    p = sorted(c for eff, cp in cores if eff == top for c in cp)
    e = sorted(c for eff, cp in cores if eff != top for c in cp)
    p1t = sorted(cp[0] for eff, cp in cores if eff == top)
    return {"P": p, "E": e, "P1T": p1t, "all": sorted(p + e), "method": method}


def detect():
    """Return a dict with P-core CPUs, E-core CPUs, one-thread-per-P-core CPUs and the detection method."""
    if os.name == "nt" and "ECOINFER_SYSFS" not in os.environ:
        return detect_windows()
    p = parse_cpu_list(_read("/devices/cpu_core/cpus", ""))
    e = parse_cpu_list(_read("/devices/cpu_atom/cpus", ""))
    method = "sysfs cpu_core/cpu_atom"
    if not p or not e:
        # Fallback: highest max frequency = P-cores.
        freqs = {}
        for c in all_online_cpus():
            f = _read(f"/devices/system/cpu/cpu{c}/cpufreq/cpuinfo_max_freq")
            if f:
                freqs[c] = int(f)
        if freqs and len(set(freqs.values())) > 1:
            top = max(freqs.values())
            p = sorted(c for c, f in freqs.items() if f == top)
            e = sorted(c for c, f in freqs.items() if f != top)
            method = "max-frequency fallback"
        else:
            p, e, method = all_online_cpus(), [], "not hybrid (all cores treated as one type)"
    # One logical CPU per physical P-core (hyper-threading siblings removed).
    p_one_thread, seen = [], set()
    for c in p:
        sib = parse_cpu_list(_read(f"/devices/system/cpu/cpu{c}/topology/thread_siblings_list", str(c)))
        key = tuple(sib)
        if key not in seen:
            seen.add(key)
            p_one_thread.append(min(sib))
    return {"P": p, "E": e, "P1T": sorted(p_one_thread), "all": sorted(set(p) | set(e)), "method": method}


def core_set_cpus(name, topo):
    """Map a symbolic core set from the config to logical CPUs. 'default' = no pinning (OS scheduler decides)."""
    table = {"P": topo["P"], "E": topo["E"], "P1T": topo["P1T"], "PE": topo["all"], "default": None}
    if name not in table:
        raise ValueError(f"Unknown core set '{name}'. Use one of: {', '.join(table)}")
    return table[name]


if __name__ == "__main__":
    t = detect()
    print(f"Detection method : {t['method']}")
    print(f"P-core CPUs      : {to_cpu_list(t['P']) or '-'}  ({len(t['P'])} logical)")
    print(f"P-core, 1 thread : {to_cpu_list(t['P1T']) or '-'}  ({len(t['P1T'])} physical)")
    print(f"E-core CPUs      : {to_cpu_list(t['E']) or '-'}  ({len(t['E'])} logical)")
