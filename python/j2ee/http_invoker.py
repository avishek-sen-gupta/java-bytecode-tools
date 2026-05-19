"""extract-http-invokers — filter spring-beans JSON to HttpInvoker proxies."""

import argparse
import json
import sys
from pathlib import Path

_HTTP_INVOKER_CLASS = (
    "org.springframework.remoting.httpinvoker.HttpInvokerProxyFactoryBean"
)


def _url_tail(service_url: str) -> str:
    return service_url.rstrip("/").split("/")[-1]


def extract_http_invokers(beans: dict) -> dict:
    """Filter UnifiedBeans dict to HttpInvokerProxyFactoryBean entries."""
    return {
        "proxies": {
            name: {
                "service_interface": info["metadata"]["serviceInterface"]["value"],
                "url_tail": _url_tail(info["metadata"]["serviceUrl"]["value"]),
            }
            for name, info in beans.get("beans", {}).items()
            if _HTTP_INVOKER_CLASS in info.get("fqcn", "")
            and info.get("metadata", {}).get("serviceInterface", {})
        }
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Filter spring-beans JSON to HttpInvokerProxyFactoryBean proxies."
    )
    parser.add_argument(
        "--beans", type=Path, help="Path to spring-beans JSON (default: stdin)"
    )
    parser.add_argument(
        "--output", type=Path, help="Write JSON to file (default: stdout)"
    )
    args = parser.parse_args()

    raw = Path(args.beans).read_text() if args.beans else sys.stdin.read()
    beans = json.loads(raw)
    out = extract_http_invokers(beans)
    out_json = json.dumps(out, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote http invokers to {args.output}", file=sys.stderr)
    else:
        print(out_json)


if __name__ == "__main__":
    main()
