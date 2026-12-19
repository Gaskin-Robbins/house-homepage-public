import argparse
import ipaddress
import re
import subprocess
from pathlib import Path, PurePosixPath


EXAMPLE_CONFIGS = {"config/house.example.json", "config/devices.example.json"}
EMAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)", re.IGNORECASE)
PHONE = re.compile(r"(?<![\w.])(?:\+1[ .-]?)?(?:\([2-9]\d{2}\)|[2-9]\d{2})[ .-]?\d{3}[ .-]?\d{4}(?![\w.])")
HOST = re.compile(r"\b[\w-]+(?:\.[\w-]+)*\.(?:ts\.net|home\.arpa|local|lan|internal)\b", re.IGNORECASE)
IPV4 = re.compile(r"(?<!\w)(?<!\d\.)(?:\d{1,3}\.){3}\d{1,3}(?!\w|\.\d)")
IPV6 = re.compile(r"(?<![\w:])f[cd][0-9a-f]{2}:[0-9a-f:]+(?![\w:])", re.IGNORECASE)
ADDRESS = re.compile(
    r"\b\d{1,6} +(?:[A-Za-z][\w'-]* +){1,5}"
    r"(?:street|road|avenue|lane|drive|boulevard|court|way|st|rd|ave|ln|dr|blvd|ct)\b",
    re.IGNORECASE,
)
PRIVATE_NETWORKS = tuple(map(ipaddress.ip_network, (
    "10.0." "0.0/8", "172.16." "0.0/12", "192.168." "0.0/16", "100.64." "0.0/10", "fc00:" ":/7",
)))


def private_config(path):
    name = PurePosixPath(path).name
    return (
        (path.startswith("config/") and path not in EXAMPLE_CONFIGS)
        or name in {"house.json", "devices.json", ".env"}
        or (name.startswith(".env.") and name != ".env.example")
    )


def privacy_findings(line):
    for email in EMAIL.finditer(line):
        domain = email[1].lower()
        if domain not in {"example.com", "example.net", "example.org", "users.noreply.github.com"} and email[0].lower() != "noreply@github.com":
            yield "non-placeholder email"
            break
    for phone in PHONE.finditer(line):
        if re.sub(r"\D", "", phone[0])[-7:-2] != "55501":
            yield "potential personal phone number"
            break
    if any(host[0].lower() != "house.home.arpa" for host in HOST.finditer(line)):
        yield "potential private hostname"
    for pattern in (IPV4, IPV6):
        for match in pattern.finditer(line):
            try:
                address = ipaddress.ip_address(match[0])
            except ValueError:
                continue
            if any(address in network for network in PRIVATE_NETWORKS):
                yield "private network IP"
                break
    if any(match[0].lower() != "123 example street" for match in ADDRESS.finditer(line)):
        yield "potential street address"


def git(*args):
    return subprocess.check_output(["git", *args]).decode("utf-8", errors="replace")


def scan_range(base, default_branch):
    if base and base != "0" * 40:
        try:
            previous = git("rev-parse", "--verify", "--quiet", f"{base}^{{commit}}").strip()
        except subprocess.CalledProcessError:
            pass
        else:
            return f"{previous}..HEAD"
    return f"refs/remotes/origin/{default_branch}..HEAD"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("revision_range", nargs="?", help="Git revision range for new commits, e.g. origin/main..HEAD")
    parser.add_argument("--range-for", nargs=2, metavar=("BASE", "DEFAULT_BRANCH"))
    args = parser.parse_args()
    if args.range_for is not None:
        print(scan_range(*args.range_for))
        return 0
    if not args.revision_range:
        parser.error("A Git revision range is required")
    findings = set()

    def check(text, location):
        for line_no, line in enumerate(text.splitlines(), 1):
            findings.update(f"{location}:{line_no}: {rule}" for rule in privacy_findings(line))

    for path in git("ls-files", "-z").split("\0"):
        if not path:
            continue
        if private_config(path):
            findings.add(f"{path}: private config is tracked")
        # Read the index, not untracked or locally modified deployment files.
        check(git("show", f":{path}"), path)

    for commit in git("rev-list", args.revision_range, "--").splitlines():
        check(git("show", "-s", "--format=%ae%n%ce", commit), f"{commit}:author/committer email")
        check(git("show", "-s", "--format=%B", commit), f"{commit}:commit message")
        for path in git("diff-tree", "-m", "--no-commit-id", "--root", "-r", "--diff-filter=AM", "--name-only", "--no-renames", "-z", commit).split("\0"):
            if path and private_config(path):
                findings.add(f"{commit}:{path}: private config was committed")
        patch = git("show", "--format=", "--diff-merges=first-parent", "--no-ext-diff", "--no-renames", "--unified=0", commit)
        path = "patch"
        for line in patch.splitlines():
            if line.startswith("+++ "):
                path = line[4:]
            elif line.startswith("+"):
                findings.update(f"{commit}:{path}: {rule}" for rule in privacy_findings(line[1:]))

    if findings:
        print("\n".join(sorted(findings)))
        return 1
    print("Privacy checks passed for tracked files and new commits.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
