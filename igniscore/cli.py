"""
CLI entry point — argparse subcommands and ASCII grid rendering.
Populated in Phase 8.
"""
import argparse


def main():
    parser = argparse.ArgumentParser(
        prog="igniscore",
        description="IgnisCore wildfire propagation and resource triage engine.",
    )
    parser.add_argument("--version", action="version", version="igniscore 0.1.0")
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser("run", help="Run the fire simulation.")
    subparsers.add_parser("test-dijkstra", help="Verify Dijkstra wavefront engine.")
    subparsers.add_parser("test-knapsack", help="Verify 0/1 knapsack allocator.")
    subparsers.add_parser("test-quadtree", help="Verify quad-tree partitioning.")
    subparsers.add_parser("test-firefighter", help="Verify firefighter solver.")
    subparsers.add_parser("benchmark-firefighter", help="Benchmark exact solver across graph sizes.")
    args = parser.parse_args()

    if args.command is None:
        parser.print_help()


if __name__ == "__main__":
    main()
