"""Command-line options for the client tool."""
import argparse


def parse_args(argv):
    """Parse CLI arguments; --request-timeout is in seconds."""
    parser = argparse.ArgumentParser(prog="tool")
    parser.add_argument("--request-timeout", type=float, default=None)
    parser.add_argument("--retries", type=int, default=0)
    return parser.parse_args(argv)


def effective_timeout(args_timeout, settings):
    """CLI value wins over the loaded settings (seconds)."""
    if args_timeout is not None:
        return args_timeout
    return settings.request_timeout
