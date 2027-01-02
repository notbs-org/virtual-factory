"""Runs the workshop: python3 -m shop. See README.md in this folder."""
import argparse
import os
import threading

from shop import connector


def main():
    parser = argparse.ArgumentParser(prog="python3 -m shop")
    parser.add_argument("--journal", default="shop.db", help="the file with everything the shop knows (shop.db)")
    parser.add_argument("--weeks-back", type=int, default=0, help="begin so many weeks ago and catch up; only for a new journal")
    parser.add_argument("--busy", type=float, default=0.85, help="how many orders come in: 0.85 lasts, more fills the shop up")
    parser.add_argument("--most", type=int, default=150, help="open orders at which customers go elsewhere")
    parser.add_argument("--port", type=int, default=8095, help="of the web page; 0 for none")
    parser.add_argument("--machines", help="the file that says which machines speak for themselves, and how: shop/machines.toml")
    parser.add_argument("--goods-in", action="store_true", default=bool(os.environ.get("SHOP_GOODS_IN")), help="trucks bring the raw parts, and people unload, count and put them away")
    parser.add_argument("--catch-up", action="store_true", help="end when the shop has reached the present minute (for tests)")
    parser.add_argument("--settled", action="store_true", help="list the refused and the unclear reports, call them put right in NABS, and end")
    args = parser.parse_args()
    if args.settled:
        journal = connector.Journal(args.journal)
        for kind, event, note in journal.refused(-1):
            print(kind, event, note)
        return print(journal.settle(), "reports are settled")
    factory = connector.Factory(args.journal, connector.Connector(), args.weeks_back, machines=args.machines, goods_in=args.goods_in, busy=args.busy, most=args.most)
    if args.port:
        from shop import server
        threading.Thread(target=server.serve, args=(factory, args.port), daemon=True).start()
    if args.catch_up:
        while factory.tick() or factory.pump() or not factory.is_done():
            pass
    else:
        factory.run()


if __name__ == "__main__":
    main()
