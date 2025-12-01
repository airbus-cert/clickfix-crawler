import base64
import csv
import os
import pickle
import re

import click
import requests


@click.command()
@click.option("--token", "-t", help="Your API token", required=True)
@click.option("--no-cache", "-n", is_flag=True, help="Do not use cached data")
@click.option(
    "--hash-file",
    "-f",
    type=click.File("r"),
    help="File containing transcation hashes to process",
    multiple=True,
    required=True,
)
def main(token, no_cache, hash_file):
    local_save = "./clickfix-crawler-data.tmp"

    try:
        assert not no_cache
        file = open(local_save, "rb")
        transactions = pickle.load(file)
    except:
        transactions = {}

    pending = []
    for file in hash_file:
        reader = csv.DictReader(file, delimiter=",")
        for row in reader:
            if row["Method"] == "Set" and (
                row["Transaction Hash"] not in transactions
                or "error" in transactions[row["Transaction Hash"]]
            ):
                pending.append(row["Transaction Hash"])

    for hash in pending:
        tr = get_transaction_data(hash, token)
        tr = deobfuscate_js(tr)
        tr = extract1(tr)
        tr = extract2(tr)
        transactions[hash] = tr

        if "error" in tr:
            print(tr["error"])

    print(list(set([tr["domain"] for tr in transactions if "domain" in tr])))

    with open(local_save, "wb") as file:
        pickle.dump(transactions, file)


def get_transaction_data(hash, token):
    chainid = "97"
    action = "eth_getTransactionByHash"
    url = f"https://api.etherscan.io/v2/api?chainid={chainid}&module=proxy&action={action}&txhash={hash}&apikey={token}"

    try:
        req = requests.get(url)
        assert req.status_code == 200

        json = req.json()
        if json["message"] == "NOTOK":
            raise Exception(json["result"])

        input = json["result"]["input"]
        script = base64.b64decode(bytearray.fromhex(input[138:]).decode()).decode()

        pattern = r"atob\(\"[A-Za-z0-9=+/]*\"\)"
        atob_in_script = re.findall(pattern, script)
        return {
            "hash": hash,
            "raw_js": base64.b64decode(atob_in_script[2][6:-1]).decode(),
        }

    except Exception as e:
        return {"hash": hash, "error": f"[get_transaction_data]: {e}"}


def deobfuscate_js(tr):
    if "error" in tr:
        return tr

    open(f"tmp/input-{tr['hash']}.js", "w").write(tr["raw_js"])
    os.system(
        f"webcrack tmp/input-{tr['hash']}.js > tmp/output-{tr['hash']}.js 2>/dev/null"
    )
    tr["deobfuscated_js"] = open(f"tmp/output-{tr['hash']}.js").readlines()
    return tr


def extract1(tr):
    if "error" in tr:
        return tr

    try:
        b64 = tr["deobfuscated_js"][-7].split(" = ")[1][1:-3]
        enc = base64.b64decode(b64).decode()

        offset = int(tr["deobfuscated_js"][-6].split(" = ")[1][:-2])
        tr["domain"] = enc[-offset::-1] + enc[:-offset:-1]
    except Exception as e:
        tr["error1"] = f"[extract1]: {e}"

    return tr


def extract2(tr):
    if "domain" in tr or "error" in tr:
        return tr

    try:
        b64 = tr["deobfuscated_js"][0].split(" = ")[1][1:-3]
        enc = base64.b64decode(b64).decode()

        tr["domain"] = (
            ".".join([x[::-1] for x in enc.split(".")[:-1]]) + "." + enc.split(".")[-1]
        )
    except Exception as e:
        tr["error"] = [tr["error1"], f"[extract2: {e}"]

    return tr


if __name__ == "__main__":
    main()
