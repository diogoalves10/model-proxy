"""Command-line options for the client tool."""
import argparse


def parse_args(argv):
    """Parse CLI arguments; --timeout-ms is in milliseconds."""
    parser = argparse.ArgumentParser(prog="tool")
    parser.add_argument("--timeout-ms", type=int, default=None)
    parser.add_argument("--retries", type=int, default=0)
    args = parser.parse_args(argv)
    if args.timeout_ms is not None and args.timeout_ms < 0:
        parser.error("--timeout-ms must be non-negative")
    return args


def effective_timeout(args_timeout_ms, settings):
    """CLI value (milliseconds) wins over the loaded settings."""
    if args_timeout_ms is not None:
        return args_timeout_ms
    return settings.timeout_ms
