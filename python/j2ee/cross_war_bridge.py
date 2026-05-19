"""bridge-cross-war CLI — join HttpInvoker proxy map (U3) with remoting endpoints (U4)."""

import argparse
import json
import sys
from pathlib import Path
from typing import TextIO


def bridge_cross_war(
    proxies: dict,
    endpoints: dict,
    warn_sink: TextIO = sys.stderr,
) -> dict:
    """Join proxy map with endpoint map on url_tail + service_interface match."""
    proxy_map = proxies.get("proxies", {})
    endpoint_map = endpoints.get("endpoints", {})

    bridges = {}
    for bean_name, proxy in proxy_map.items():
        url_tail = proxy["url_tail"]
        endpoint = endpoint_map.get(url_tail)
        if endpoint is None:
            continue
        if proxy["service_interface"] != endpoint["service_interface"]:
            print(
                f"WARNING: service_interface mismatch for '{bean_name}' (url_tail='{url_tail}'): "
                f"proxy has '{proxy['service_interface']}', "
                f"endpoint has '{endpoint['service_interface']}'",
                file=warn_sink,
            )
            continue
        bridges[url_tail] = {
            "service_interface": proxy["service_interface"],
            "url_tail": url_tail,
            "server_ref": endpoint["ref"],
        }

    return {"bridges": bridges}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Join HttpInvoker proxy map with remoting endpoint map."
    )
    parser.add_argument(
        "--proxies", type=Path, required=True, help="Path to extract-http-invokers JSON"
    )
    parser.add_argument(
        "--endpoints",
        type=Path,
        required=True,
        help="Path to parse-remoting-config JSON",
    )
    parser.add_argument(
        "--output", type=Path, help="Write JSON to file (default: stdout)"
    )
    args = parser.parse_args()

    proxies = json.loads(Path(args.proxies).read_text())
    endpoints = json.loads(Path(args.endpoints).read_text())
    out = bridge_cross_war(proxies, endpoints)
    out_json = json.dumps(out, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote bridges to {args.output}", file=sys.stderr)
    else:
        print(out_json)


if __name__ == "__main__":
    main()
