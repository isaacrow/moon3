"""Tells the app where to send its link in Discord, once. The app must be open.
The address you paste goes only to the app on this computer, which locks it with the Windows account.
python tools/connect_discord.py            connect (or change the channel)
python tools/connect_discord.py forget     disconnect
"""
import getpass
import sys

from connect_telegram import app


def main():
    if sys.argv[1:] == ["forget"]:
        app(do="unhook")
        return print("Discord is disconnected.")
    print("In Discord: make a server only you are in (the + button, 'Create My Own').\n"
          "Then: the gear beside its channel > Integrations > Webhooks > New Webhook > Copy Webhook URL.\n")
    while True:
        t = getpass.getpass("Paste the webhook URL here and press Enter (it stays invisible): ").strip()
        if not t:
            return print("Nothing was changed.")
        try:
            s = app(do="hook", hook=t)
            break
        except ValueError as e:
            print(e)
    if not s["on"]:
        app(do="switch", on=True)
    print("Connected. A test message is in your channel now. The link comes there every time the PC starts.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nNothing was changed.")
