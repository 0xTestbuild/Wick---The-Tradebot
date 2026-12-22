# Live use: a design, not a feature

This release refuses live trading. The companion accepts only a trading program in PAPER mode, the adapter refuses an engine in live mode, and Horizon Lab has its own refusal. There is no setting that changes this. The following would have to be built and reviewed first.

1. **Own account.** Each owner uses their own broker account under their own agreement. Wick never holds money or pools orders.
2. **Credentials.** Kept in the operating system's store: Windows Credential Manager, macOS Keychain, or Secret Service on Linux. Entered in the companion on the computer, never in a chat, a file, a command line or the robot. The key should allow trading without withdrawals.
3. **Activation.** Off after installation. The owner types the account's last digits and a limit for each order, each day and the total. It expires after 24 hours. LIVE is then on every linked screen on a red bar.
4. **Limits.** Checked on the computer directly before sending, together with the trading program's own rules. The lower limit wins. Raising a limit needs a new activation.
5. **Automatic trading.** A separate opt in with its own limits, never carried over from paper mode. Any pause or USB loss stops new entries.
6. **Stronger approval.** The USB messages protect against mistakes, not against another program on the same computer. Live use needs a secret shared at pairing and signed approvals with a counter.
7. **Exits.** Protective orders should rest at the broker, because a computer can crash or sleep.
8. **Evidence first.** A completed run on the broker's practice system for each supported broker, including lost replies, partial fills and restarts, plus a legal review for each country of sale.

A strategy that loses on paper will not get better with real money. This repository's own study found that buying and holding did better than the bot.
