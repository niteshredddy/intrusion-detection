"""Create tiny fake copies of every dataset format so the pipeline can be smoke-tested without the real data."""
import io, os, sys, zipfile
import numpy as np, pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ids_mtran.data import NSL_FEATURES

def make(root, n=600, seed=0):
    os.makedirs(root, exist_ok=True)
    rng = np.random.default_rng(seed)
    # NSL-KDD (no header, 43 cols)
    attacks = ["normal", "neptune", "smurf", "ipsweep", "nmap", "guess_passwd", "warezclient", "buffer_overflow", "rootkit"]
    for fn, m in (("KDDTrain+.txt", n), ("KDDTest+.txt", n // 3)):
        d = pd.DataFrame(rng.random((m, 41)) * 100, columns=NSL_FEATURES)
        d["protocol_type"] = rng.choice(["tcp", "udp", "icmp"], m)
        d["service"] = rng.choice(["http", "ftp_data", "private", "smtp"], m)
        d["flag"] = rng.choice(["SF", "S0", "REJ"], m)
        lab = rng.choice(attacks, m, p=[.4, .2, .1, .08, .07, .05, .05, .03, .02])
        d["neg"] = lab; d["diff"] = 20
        d["same_srv_rate"] += (lab != "normal") * 50          # make it learnable
        d.to_csv(os.path.join(root, fn), header=False, index=False)
    # UNSW-NB15
    cats = ["Normal", "Generic", "Exploits", "Fuzzers", "DoS", "Reconnaissance", "Analysis", "Backdoor"]
    for fn, m in (("UNSW_NB15_training-set.csv", n), ("UNSW_NB15_testing-set.csv", n // 2)):
        d = pd.DataFrame(rng.random((m, 20)), columns=[f"f{i}" for i in range(20)])
        d.insert(0, "id", range(m))
        d["proto"] = rng.choice(["tcp", "udp", "arp"], m); d["service"] = rng.choice(["-", "http", "dns"], m)
        d["state"] = rng.choice(["FIN", "INT", "CON"], m)
        d["attack_cat"] = rng.choice(cats, m); d["label"] = (d["attack_cat"] != "Normal").astype(int)
        d.to_csv(os.path.join(root, fn), index=False)
    # CIC-DDoS 2019 zips (leading-space column names, Infinity strings, Flow ID / IPs)
    def cic_csv(labels, m):
        d = pd.DataFrame(rng.random((m, 30)) * 1e3, columns=[f" Feat {i}" for i in range(30)])
        d[" Feat 3"] = d[" Feat 3"].astype(object); d.loc[:5, " Feat 3"] = "Infinity"
        d.insert(0, "Unnamed: 0", range(m)); d.insert(1, "Flow ID", "a-b-1-2-6")
        d.insert(2, " Source IP", "1.1.1.1"); d.insert(3, " Destination IP", "2.2.2.2"); d.insert(4, " Timestamp", "2018-11-03")
        d[" Label"] = rng.choice(labels, m)
        return d.to_csv(index=False)
    for zn, files in (("CSV-01-12.zip", {"01-12/DrDoS_DNS.csv": ["BENIGN", "DrDoS_DNS"], "01-12/UDPLag.csv": ["BENIGN", "UDP-lag", "WebDDoS"]}),
                      ("CSV-03-11.zip", {"03-11/LDAP.csv": ["BENIGN", "LDAP"], "03-11/Syn.csv": ["BENIGN", "Syn"]})):
        with zipfile.ZipFile(os.path.join(root, zn), "w") as z:
            for name, labs in files.items():
                z.writestr(name, cic_csv(labs, n))
    # NF-* zips
    for zn, atk in (("NF-BoT-IoT.zip", ["Benign", "DDoS", "Reconnaissance"]), ("NF-ToN-IoT.zip", ["Benign", "ddos", "scanning"]),
                    ("NF-UNSW-NB15.zip", ["Benign", "Exploits", "Fuzzers"]), ("NF-CSE-CIC-IDS2018.zip", ["Benign", "Bot", "Infilteration"])):
        d = pd.DataFrame(rng.random((n, 8)) * 1e4, columns=["L4_SRC_PORT", "L4_DST_PORT", "PROTOCOL", "IN_BYTES", "OUT_BYTES", "IN_PKTS", "OUT_PKTS", "FLOW_DURATION_MILLISECONDS"])
        d.insert(0, "IPV4_SRC_ADDR", "1.1.1.1"); d.insert(1, "IPV4_DST_ADDR", "2.2.2.2")
        d["Attack"] = rng.choice(atk, n); d["Label"] = (d["Attack"] != atk[0]).astype(int)
        with zipfile.ZipFile(os.path.join(root, zn), "w") as z:
            z.writestr(zn.replace(".zip", ".csv"), d.to_csv(index=False))
            # Real NF zips also ship this schema sidecar (no Label/Attack); the loader must skip it.
            sidecar = pd.DataFrame({"Feature": ["L4_SRC_PORT", "IN_BYTES"], "Description": ["port", "bytes"]})
            z.writestr("NetFlow_v2_Features.csv", sidecar.to_csv(index=False))

if __name__ == "__main__":
    make(sys.argv[1] if len(sys.argv) > 1 else "/tmp/ids_fake")
    print("ok")
