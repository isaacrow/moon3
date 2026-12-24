"""Sets the Telegram bot up, once: paste the token, press Start in Telegram, done.
The app must be open. The token goes only to the app on this computer, which locks it with the Windows account.
python tools/connect_telegram.py            connect (or change the bot)
python tools/connect_telegram.py forget     disconnect
"""
import getpass
import json
import sys
import time
import urllib.error
import urllib.request
import webbrowser

APP = "http://127.0.0.1:8790/api/share"


def app(**d):
    q = urllib.request.Request(APP, json.dumps(d).encode() if d else None, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(q, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise ValueError(json.load(e).get("error") or "That did not work.") from None
    except OSError:
        sys.exit("The app is not open. Start it with 'Start Manuscript Reader', then run this again.")


def reach():
    """Can this computer talk to Telegram at all?"""
    try:
        urllib.request.urlopen("https://api.telegram.org/", timeout=10).close()
    except urllib.error.HTTPError:
        pass
    except OSError:
        return False
    return True


def main():
    if sys.argv[1:] == ["forget"]:
        app(do="forget")
        return print("The bot is disconnected.")
    s = app()
    if s["paired"] and input(f"Already connected to @{s['bot']}. Use another bot? (y/n) ").strip().lower() != "y":
        return
    while not reach():
        if input("This computer cannot reach Telegram: the network blocks it.\nTurn on a VPN on this computer, then press Enter to try again (or type q to stop): ").strip().lower() == "q":
            return print("Nothing was changed.")
    while not s["bot"] or s["paired"]:
        t = getpass.getpass("Paste the bot token and press Enter (it stays invisible): ").strip()
        if not t:
            return print("Nothing was changed.")
        try:
            s = app(do="token", token=t)
        except ValueError as e:
            print(e)
    if not s["on"]:
        s = app(do="switch", on=True)
    print(f"\nThe token works. Your bot is @{s['bot']}.\nTelegram opens now: press Start there. If it does not open, use this address:\n{s['pair']}\n")
    webbrowser.open(s["pair"])
    for _ in range(150):
        time.sleep(2)
        if app()["paired"]:
            return print("Connected. The bot has sent you the link. Send it a photo or a PDF to add it.")
    print("Start was not pressed yet. Run this again to get the address once more.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nNothing was changed.")
