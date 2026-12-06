# Pharma Khaato 2.5.3 whole-app bug audit (December 2026)

Branch: `feature/ui-cleanup-audit`, based on `origin/main` at `3e6c68d`.
Regression tests: `tests/test_audit_sweep.py` (14 tests).
Baseline before the audit: 628 tests passing on `origin/main`.

## Method

Every finding was proven before it was fixed. A test was written first, run
against the original file taken from `git show HEAD:`, seen to fail, and then
run again against the fix. One exception is noted under F2.

The sweep combined four methods:

- **Reading.** Every money, stock, credit, cash, backup, sign-in and
  shop-network path in `core/` and `models/` was read line by line, together
  with the controllers that call it.
- **Static scans** (AST scripts, kept out of the repository):
  - every controller call that reaches a model, compared with the shop-network
    `OPERATIONS` table and the counter-local handlers (117 of 117 covered);
  - every controller call made on the Qt UI thread;
  - every background-task error callback whose argument reaches visible text;
  - every `tasks.run` used for search or reports (they must use `run_latest`);
  - every text-mode `open()` without an encoding;
  - ruff, for undefined names and unused code.
- **Scenario probes.** Throwaway tests (not committed) ran mixed real flows
  through `scripts/financial_reconciliation.py`, then checked that it reported
  no issues. The flows:
  - split "Cash + Khatoo" sales, with full and partial returns;
  - credit sales that were paid off and then returned;
  - credit payment reversal;
  - closing a cash shift.
- **Platform checks.** Windows and Linux differences in file locking, text
  encodings, receipt fonts and printing.

## Fixed (each has a regression test)

| # | Area | Problem | Fix |
|---|------|---------|-----|
| F1 | `core/settings_service.py` | Changing sales tax, discounts or the credit limit left no audit record, although every later bill depends on them. | One `SETTINGS_CHANGED` audit row, written in the same transaction, lists each changed key as old value → new value. Unchanged saves, refused saves and per-computer display preferences write no row. |
| F2 | `ui/app/application.py` | The periodic system check had no error handler. If the main computer or the database became unreachable, the status bar kept showing the last "Ready" state. | The check now runs through `RuntimeStatus`. A failed check shows "System check unavailable". The test proves the new behaviour. It could not run against the old code, which had no function to call, so it fails there with an import error rather than an assertion. |
| F3 | `core/health_service.py` | System-check messages showed raw exception text and full folder paths in the status bar. | The status bar shows plain messages that point to Settings → System & Recovery. Details go to the log only. |
| F5 | `core/hold_sale_service.py`, `ui/screens/pos_screen.py` | After a held sale was resumed, the customer label showed `Customer CUST_…` or the customer's full CNIC, and the customer name was lost. | The held draft keeps the customer's name. The label never shows the internal key or a CNIC. |
| F6 | `ui/widgets/pos_widgets.py` | The Held Sales list showed the internal customer key or CNIC. | The list shows the customer's name, "Walk-in customer" or "Registered customer". |
| F7 | `core/counter_preferences.py` | Display density was saved on the main computer, not on each counter, unlike theme and text size. A counter reached the main computer for it on the UI thread. | `display_density` is now a counter-local preference. |
| F8 | `ui/screens/inventory_screen.py` | Add Supplier saved on the UI thread (on a counter, up to the 15-second network timeout) with no retry-safe operation ID. | The save runs in the background with an operation ID, and the button shows "Saving…". |
| F9 | `core/receipt_service.py`, `ui/widgets/printer_setup_dialog.py` | A failed printer test showed the operating-system print error. If the worker crashed, it showed the full Python traceback. | Both show plain guidance. The raw error is logged. |
| F10 | `ui/app/async_tasks.py` | Background-task failures were never logged. Screens show a friendly message, so support had no evidence of what failed. | Every worker failure is logged with its traceback to `PharmaKhaatoTasks`. |

F4 (a possible crash in the system check from the backup destination) was
withdrawn after reading: `backup_destination_status()` catches its own errors.

## Checked and found correct

- **Shop network (LAN).**
  - Every controller-to-model call is covered by `OPERATIONS` or handled
    locally on the counter.
  - Actor fields (`employee_id`, `operator_id`, `actor_id`, `terminal_id`) are
    forced by the server.
  - Cash-session ownership is checked.
  - The manager-approval budget is enforced.
  - The client uses HTTPS with a pinned certificate and a 15-second timeout.
- **Cash drawer.**
  - Expected cash is opening cash + cash sales + cash credit collections +
    cash in − cash out − refunds.
  - Digital tenders never change it.
  - Reversing a credit payment records a cash-out.
- **Returns.**
  - The returned quantity is capped at the quantity sold.
  - Full and partial returns of split "Cash + Khatoo" sales leave the drawer
    and the customer's balance consistent.
  - Reconciliation of mixed scenarios is clean.
- **Stock.** `Products.stock_quantity` equals the sum of `Batch.quantity` on
  every write path.
- **Khatoo credit payments.**
  - A payment cannot exceed the amount owed.
  - Payments are idempotent by operation ID and audited.
  - Cash payments are tied to the open shift.
- **Discounts.**
  - A manager approval is bound to the cashier, the subtotal and the discount.
    It lasts five minutes and is used once, inside the sale's own transaction.
  - The discount is capped at the subtotal.
  - The owner's own discounts need no second approval.
- **Sign-in.**
  - Lockout is persistent.
  - Counters have their own lockout key, so the shop Wi-Fi cannot lock the
    owner out of the main computer.
  - Passwords use PBKDF2, with a rehash on sign-in.
- **Backup and restore.**
  - Snapshots are integrity-checked and signed.
  - The restore swap uses a journal and recovers after a crash.
  - Admin restore checks permission and is blocked on counters.
  - Pre-login recovery requires the shop recovery key plus an administrator or
    manager account from the snapshot.
- **Migrations.**
  - Migrations run in version order. Duplicate version numbers are rejected.
  - Checksums are verified, and each migration runs in its own transaction.
  - A verified safety backup is made before upgrading an existing database.
- **Files and text.**
  - Every text file is opened with an explicit encoding.
  - CSV export uses `newline=''` and `utf-8-sig`, with a spreadsheet-formula
    guard.
- **Single instance.** `QLockFile` is safe on Linux (flock) and on Windows
  (open handle).
- **Receipts.**
  - Customer keys and CNICs are masked.
  - The "Courier New" receipt font falls back to Liberation Mono (monospace) on
    Linux.
- **UI.**
  - Search screens use `run_latest`, so stale results are dropped.
  - No other screen shows error text from a background task.
  - "Sale #…" is the printed receipt number and is meant for operators.
- **Scripts.**
  - `demo_mode.py` refuses any data folder other than the repository's
    `.demo-data`.
  - `financial_reconciliation.py` opens the database read-only.

## Found and left (low risk, for the owner to schedule)

- **Held sales after a restart.** Restarting the main computer resets held
  sales that a counter has resumed but not finished. Checkout then says the held
  sale is no longer available. No money or stock drifts.
- **First-run wizard.** `complete_initial_setup` runs on the UI thread. It
  runs once, and the password hashing takes under a second.
- **Printer list.** The Printer Setup dialog lists printers on the UI thread.
  With Windows network printers this may pause the window; this needs a check
  on real hardware.
- **Lockout write failure.** If the lockout record cannot be written, sign-in
  continues ("fails open"). The failure is logged.
- **Pre-migration backups are unsigned.** They can be restored by a signed-in
  administrator, but not through pre-login recovery.
- **Split-sale timestamp format.** On split sales, `Credit_Payment.paid_at` uses
  ISO format, unlike `business_timestamp()` everywhere else. Sorting is
  unaffected.
- **Active cash session on a database error.** `get_active_session` returns
  "no active session" on a database error, instead of an error. The UI then
  asks for a shift to be opened.
- **Profit report.** Products that share a name are merged into one row.
- **Dead code.**
  - `ui/widgets/tax_settings.py` is not imported anywhere.
  - The `ManagerAuthModel.issue_approval` entry in `OPERATIONS` is never used.
- **Minor.** The migration checksum reads each file without closing it
  explicitly.
