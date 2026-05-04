import json
import os
import random
import re
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from ipaddress import IPv4Network
from time import time, sleep
from typing import Union, Set

import requests
from UltraDict import UltraDict
from flask import Flask
from stem import StreamStatus, SocketError, InvalidArguments, InvalidRequest
from stem.control import Controller
from stem.response.events import CircuitEvent
import dns.message
import httpx

from env import REQUEST_TIMEOUT, VAL_N, VAL_K, PREFIX_LEN, CIRCUIT_TTL, DoH_Providers, DoH_Providers_list

app = Flask(__name__)


@app.route("/http/<domain>/<path:challenge>")
def http_acme_proxy(domain: str, challenge: str):
    return acme_proxy("http", domain, challenge)


@app.route("/https/<domain>/<path:challenge>")
def https_acme_proxy(domain: str, challenge: str):
    return acme_proxy("https", domain, challenge)

@app.route("/dohot/<qdomain>/<qtype>")
def dns_acme_proxy(qdomain: str, qtype: str):
    return dohot_acme_proxy("doh", qdomain, qtype)

def acme_proxy(protocol: str, domain: str, challenge: str):
    req_start = time()

    votes = {}
    results = []
    current_circuits = set()
    stream_exits, target_exits = {}, {}
    url = f"{protocol}://{domain}/{challenge}"
    futures = []
    max_vote = 0

    while True:
        # n_threads = VAL_K - max_votes(votes)
        n_threads = VAL_K - max_vote
        with ThreadPoolExecutor(n_threads) as pool:
            futures += [pool.submit(get, url) for _ in range(n_threads)]
            # for _ in range(n_threads):
            #     future = pool.submit(get, url, mode)
            #     stream_id = 0
            #     while stream_id == 0:
            #         sleep(0.1)
            #         stream_ids = {stream.id for stream in ctrl.get_streams() if stream.status == StreamStatus.NEW and stream.target_address == domain}
            #         new_stream_ids = sorted(stream_ids - {stream_id for stream_id, _ in futures})
            #         stream_id = new_stream_ids[-1] if len(new_stream_ids) > 0 else 0
            #     futures.append((stream_id, future))
            # sleep(0.1)
            t = time()
            done_future = [future for future in futures if future.done()]
            # while len(target_exits) < n_threads and time() < t + REQUEST_TIMEOUT:
            while len(done_future) < n_threads and time() < t + REQUEST_TIMEOUT:
                try:
                    for stream in ctrl.get_streams():
                        if stream.status == StreamStatus.NEW and stream.target_address == domain:
                            while True:
                                available_circs = [circ for circ in ctrl.get_circuits() if circ.status == "BUILT" and len(circ.path) > 1 and circ.id not in current_circuits and created.get(circ.id, 0) + CIRCUIT_TTL > time()]
                                try:
                                    circ = random.choice(available_circs)
                                    ctrl.attach_stream(stream.id, circ.id)
                                    stream_exits[stream.id] = exit_ip_of(circ)
                                    current_circuits.add(circ.id)
                                    if not created.get(circ.id):
                                        created[circ.id] = time()
                                    break

                                except (InvalidArguments, InvalidRequest):
                                    n_threads -= 1
                                    break
                                except IndexError:
                                    sleep(0.5)
                                except:
                                    sleep(0.1)

                        elif any(stream.status == status for status in [StreamStatus.SUCCEEDED, StreamStatus.FAILED, StreamStatus.DETACHED, StreamStatus.CLOSED]) and stream_exits.get(stream.id):
                            target_exits[stream_exits[stream.id]] = stream.target_address
                            if stream.status == StreamStatus.DETACHED:
                                ctrl.close_stream(stream.id)
                except:
                    sleep(0.1)
                done_future = [future for future in futures if future.done()]

            while len(futures) > 0:
                # done_futures = [(stream_id, future) for stream_id, future in futures if future.done()]
                # for stream_id, future in done_futures:
                done_futures = [future for future in futures if future.done()]
                for future in done_futures:
                    try:
                        result = brev(future.result(timeout=1))
                        # futures.remove((stream_id, future))
                        # results.append((stream_exits[stream_id], target_exits.get(stream_exits[stream_id]), result))
                        futures.remove(future)
                        results.append(result)
                        votes[result] = votes.setdefault(result, 0) + 1
                        max_vote = max(max_vote, votes[result])
                    except (TimeoutError, KeyError):
                        pass

        # if max_votes(votes) >= VAL_K:
        if max_vote >= VAL_K:
            output, vote = sorted(votes.items(), key=lambda x: x[1])[-1]
            break
        elif sum(votes.values()) >= VAL_N:
            output, vote = "ERROR", max_votes(votes)
            break

    log(req_start=req_start, req_end=time(), ok="ERR" not in output, domain=domain, results=results)
    return output

def dohot_acme_proxy(mode: str, qdomain: str, qtype: str):
    req_start = time()

    votes = {}
    results = []
    current_circuits = set()
    stream_exits, target_exits = {}, {}
    # url = f"https://cloudflare-dns.com/dns-query?name={domain}&type={qtype}"
    # url = f"https://dns.emaildcv.xyz/zxcvbnm?name={domain}&type={challenge}"
    # domain = "cloudflare-dns.com"
    # domain = "dns.emaildcv.xyz"
    max_vote = 0
    available_doh = DoH_Providers_list.copy()
    random.shuffle(available_doh)
    used_doh = []
    futures = []
    while True:
        # n_threads = VAL_K - max_votes(votes)
        n_threads = VAL_K - max_vote
        with ThreadPoolExecutor(n_threads) as pool:
            for _ in range(n_threads):
                random_doh = available_doh.pop()
                used_doh.append(random_doh)
                future = pool.submit(post, DoH_Providers[random_doh], qdomain, qtype)
                futures.append((random_doh, future))
            # futures += [pool.submit(get, url, mode) for _ in range(n_threads)]
            # for _ in range(n_threads):
            #     future = pool.submit(get, url, mode)
            #     stream_id = 0
            #     while stream_id == 0:
            #         sleep(0.1)
            #         stream_ids = {stream.id for stream in ctrl.get_streams() if stream.status == StreamStatus.NEW and stream.target_address == domain}
            #         new_stream_ids = sorted(stream_ids - {stream_id for stream_id, _ in futures})
            #         stream_id = new_stream_ids[-1] if len(new_stream_ids) > 0 else 0
            #     futures.append((stream_id, future))
            # sleep(0.1)
            t = time()
            done_future = [future for _, future in futures if future.done()]
            # while len(target_exits) < n_threads and time() < t + REQUEST_TIMEOUT:
            while len(done_future) < n_threads and time() < t + REQUEST_TIMEOUT:
                try:
                    for stream in ctrl.get_streams():
                        # if stream.status == StreamStatus.NEW and stream.target_address == domain:
                        if stream.status == StreamStatus.NEW and stream.target_address in used_doh:
                            while True:
                                available_circs = [circ for circ in ctrl.get_circuits() if circ.status == "BUILT" and len(circ.path) > 1 and circ.id not in current_circuits and created.get(circ.id, 0) + CIRCUIT_TTL > time()]
                                try:
                                    circ = random.choice(available_circs)
                                    ctrl.attach_stream(stream.id, circ.id)
                                    stream_exits[stream.id] = exit_ip_of(circ)
                                    current_circuits.add(circ.id)
                                    if not created.get(circ.id):
                                        created[circ.id] = time()
                                    break

                                except (InvalidArguments, InvalidRequest):
                                    n_threads -= 1
                                    break
                                except IndexError:
                                    sleep(0.5)
                                except:
                                    sleep(0.1)

                        elif any(stream.status == status for status in [StreamStatus.SUCCEEDED, StreamStatus.FAILED, StreamStatus.DETACHED, StreamStatus.CLOSED]) and stream_exits.get(stream.id):
                            target_exits[stream_exits[stream.id]] = stream.target_address
                            if stream.status == StreamStatus.DETACHED:
                                ctrl.close_stream(stream.id)
                except:
                    sleep(0.1)
                done_future = [future for _, future in futures if future.done()]

            while len(futures) > 0:
                # done_futures = [(stream_id, future) for stream_id, future in futures if future.done()]
                done_futures = [(random_doh, future) for random_doh, future in futures if future.done()]
                # done_futures = [future for future in futures if future.done()]
                # for stream_id, future in done_futures:
                for random_doh, future in done_futures:
                    try:                        
                        result = future.result(timeout=1)
                        # try:
                        #     data = json.loads(response)
                        #     answers = data.get("Answer", [])
                        #     result = [item.get("data").strip() for item in answers if "data" in item]
                        #     # soa_data = data["Answer"][0]["data"]
                        #     # parts = soa_data.split()
                        #     # result = f"{parts[0]} {parts[1]}"
                        #     # result = brev(result)
                        # except:
                        #     result = brev(response)

                        # futures.remove((stream_id, future))
                        # results.append((stream_exits[stream_id], target_exits.get(stream_exits[stream_id]), result))
                        futures.remove((random_doh, future))
                        results.append((random_doh, result))
                        if isinstance(result, str):
                            votes[result] = votes.setdefault(result, 0) + 1
                            max_vote = max(max_vote, votes[result])
                        else:
                            votes[frozenset(result)] = votes.setdefault(frozenset(result), 0) + 1
                            max_vote = max(max_vote, votes[frozenset(result)])
                    except (TimeoutError, KeyError):
                        pass

        # if max_votes(votes) >= VAL_K:
        if max_vote >= VAL_K:
            output, vote = sorted(votes.items(), key=lambda x: x[1])[-1]
            break
        elif sum(votes.values()) >= VAL_N:
            output, vote = "ERROR", max_votes(votes)
            break

    log(req_start=req_start, req_end=time(), ok="ERR" not in output, domain=qdomain, results=results)
    if isinstance(output, frozenset):
        output = list(output)
    return output

def subnet_of(ip: str) -> IPv4Network:
    return IPv4Network(f"{ip}/{PREFIX_LEN}", strict=False)


def subnets_in_use() -> Set[IPv4Network]:
    return {subnet_of(exit_ip_of(circ)) for circ in ctrl.get_circuits()}


def exit_ip_of(circ: Union[CircuitEvent, str]) -> str:
    try:
        if isinstance(circ, str):
            circ = ctrl.get_circuit(circ)
        return ctrl.get_network_status(circ.path[-1][0]).address
    except (IndexError, ValueError):
        return "0.0.0.0"


def max_votes(votes: dict) -> int:
    try:
        return max(votes.values())
    except ValueError:
        return 0


def post(url: str, qdomain: str, qtype: str):
    headers = {
        "content-type": "application/dns-message",
        "accept": "application/dns-message",
        "Connection": "close"
    }
    query = dns.message.make_query(qdomain, qtype)
    wire = query.to_wire()
    try:
        r = client.post(url, content = wire, headers = headers, timeout=REQUEST_TIMEOUT)
        r.raise_for_status()
        response = dns.message.from_wire(r.content)
        results = []
        for answer in response.answer:
            for item in answer.items:
                results.append(item.to_text())
        return results
    except Exception as e:
        return f"ERR: {e.__class__}"
    

def get(url: str) -> str:
    try:
        r = sess.get(url, allow_redirects=False, timeout=REQUEST_TIMEOUT)
        r.raise_for_status()
        return r.text
    except Exception as e:
        return f"ERR: {e.__class__}"


def log(**data):
    with open(f"/app/logs/app-{PID}.log", "a") as f:
        data = {k: list(v) if isinstance(v, (set, frozenset)) else v for k, v in data.items()}
        f.write(json.dumps(data) + "\n")


def brev(s: str, max_len: int = 100) -> str:
    return f"{s[:int(max_len / 2)]} ..[{len(s) - max_len}].. {s[-int(max_len / 2):]}" if len(s) > max_len + 9 else s


def is_ip(s: str) -> bool:
    return re.match("[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}", s) is not None


sess = requests.session()
sess.proxies = {"http": "socks5h://127.0.0.1:9050",
                "https": "socks5h://127.0.0.1:9050"}

client = httpx.Client(http2=True, proxy="socks5h://127.0.0.1:9050")

while True:
    try:
        ctrl = Controller.from_port()
        break
    except SocketError:
        sleep(2)
ctrl.authenticate()

created = UltraDict(name="circuit_creation")
PID = os.getpid()


if __name__ == '__main__':
    app.run()
