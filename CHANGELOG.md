# Changelog

All notable product changes are recorded here. Dates refer to the engineering/release line; a build is not a production release until its launch-candidate gates and manual hardware acceptance are complete.

## Unreleased — Linux updates

- **Ubuntu: Start Installer did nothing.** The app handed the update to App Center, which as a snap cannot read the private temporary folder the update was saved in. On Linux the verified update is now saved in the Downloads folder, and the app shows one Terminal command, with a Copy button, that closes Pharma Khaato, installs the update and opens it again. Shops on 2.5.2 or 2.5.3 use the command in the [update guide](docs/UPGRADE_2_5_3.md) once.

## 2.5.3 — New sign-in, profit report and labels

Fixes two crashes found in 2.5.2 and adds tools that read data, print or export. No database change: shops update from 2.5.2, 2.5.1 or 2.5.0 with their records, and can return to 2.5.2. [Update instructions](docs/UPGRADE_2_5_3.md) · [Release notes](docs/releases/2.5.3.md)

Fixes
- Keys pressed in the cart no longer crash the app (`Qt.Key_Hyphen` does not exist in PySide6).
- Windows are closed and deleted before the app exits, so closing on Ubuntu no longer ends in a segmentation fault from late Qt teardown.
- The owner's own discounts skip manager approval; the checkout reads the seller's role inside the sale transaction. Cashiers still need approval above their limit.
- Running the test suite no longer writes into a real shop's `app.log`.

New
- Khata-capsule logo as the window, taskbar, Windows installer and Linux menu icon; the window title names the pharmacy.
- Sign-in shows the shop, this computer's role, the last backup and open shifts (read off the UI thread), with Show password, a Caps Lock warning, Forgot password? with recovery codes, and a confirmed "Set up another pharmacy". Its text follows the text-size setting.
- Profit report (owner): revenue minus the cost of the batches sold, with the bill discount shared across lines, tax excluded, returns counted on their return date, and lines without a batch cost listed separately.
- Customer Dues Outstanding on the owner overview; Export Report saves the overview and the open report as UTF-8 CSV with BOM, with formula cells escaped.
- Same-salt, same-strength alternatives on New Sale when a medicine is out of stock; the cashier chooses.
- Send on WhatsApp builds a `wa.me` link with the receipt for the customer's Pakistani mobile number, from New Sale and Returns & Refunds; nothing is sent automatically.
- Print Labels: Code 128 barcode labels with name, price and expiry, with size in mm and a preview. A product without a barcode can be given `PK` + its id, which is audited.

## 2.5.2 — Field test fixes

Fixes from field testing 2.5.1. No database change: shops update from 2.5.1 or 2.5.0 with their records, and can return to 2.5.1. [Update instructions](docs/UPGRADE_2_5_2.md) · [Release notes](docs/releases/2.5.2.md)

Money and access
- Cash paid out (cash-out, cash refunds, credit-payment reversals) can no longer exceed the cash the counter's drawer should hold.
- A pharmacist or owner can refund or reverse a payment at a counter where a cashier's shift is open; the drawer used is always that counter's open shift, never another counter's. Cashiers always use their own shift.
- Stock changes (receiving, new products and suppliers, product edits, count corrections) check the staff member's permission inside the core services, not only on screen. With no signed-in user, no screen opens.
- Failed password checks from counters on the shop network (sign-in and discount approval) have their own lock, so guessing passwords over Wi-Fi cannot lock the owner out of the main computer. Owner access recovery clears both locks.
- A shop-network counter cannot use the name "local", which belongs to the main computer's drawer; a counter already signed in under that name must sign in again.
- A network sale with no checkout identity is refused instead of being accepted as the text "None".

Dates and speed
- Every business date (reports, receipts, expiry checks, customer and approval records) follows shop time. Sign-in and the shop checklist warn when the PC's time zone differs from shop time.
- Till name search uses the text index once instead of once per batch. On a 10,000-product catalog, searches that took 5-53 seconds now take 3-15 ms.
- Transactions that hold the shared database lock long enough to stall other counters are logged with their caller and any time spent waiting for another program's lock (`PHARMA_KHAATO_SLOW_TRANSACTION_MS`, default 500 ms).

Screens and receipts
- The till fits 1280x720, 1366x768 at 125% text and 1024x768 screens without scrolling to pay: compact payment buttons, cash received and Complete Sale always visible, Sign Out pinned below the navigation, and two-line medicine names in the cart.
- Clear and Process Return stay visible on short screens.
- Number boxes, drop-downs and date fields show their arrows in both themes.
- A short cash payment shows on red and an amount added to customer dues on amber, instead of on the green change box. The "Cash is short" notice clears once the cash or the bill changes.
- The cart's unit box shows the pack and its count ("Strip (10)", full name in its tooltip), so medicine names keep their width on small screens.
- Settings show empty shop-detail boxes with their hints instead of "NOT_CONFIGURED".
- Receipts print full medicine names on a continuation line, and wrap long shop names, addresses and footers within the paper width.
- The navigation scrollbar uses the sidebar's colours.
- The receipt generator is split into one function per template, with output unchanged.

Each fix above has a regression test, and each test fails on 2.5.1 except the guard for the owner-recovery lock reset. The changes were also checked by launching the app at 1280x720, 1366x768 (100% and 125%, dark) and 1024x768: setup, sign-in, scanner and keyboard sales, a short payment, a credit sale and every screen.

<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:b3c8a23161375ece5c1c3a8676b7851607e988576152465c72d7e1af63f7bb3e -->

## Unreleased — Recovery and release verification

- Stop interrupted-restore recovery when the preserved original is missing; keep the recovery journal and surviving files for support instead of allowing an empty shop to be initialized.
- Restore SQLite journals before the main database so an interrupted recovery remains retryable.
- Repair the documented release-gate command and reject malformed worksheets, invalid approval dates and non-text evidence without a traceback.
- These repairs preserve the existing requirement for native Windows/Linux checks and real pharmacy acceptance before release.

## 2.4.1 — Recording review fixes

<!-- /coderabbit-ai-generated:v1 -->

- Fixed dark-mode stock forms, expanding stock-entry layout, expiry labels and current-month calendar navigation.
- Kept bill total and change beside Complete Sale and removed generated customer references from selection.
- Updated shift status immediately after opening/closing and retained the saved closing summary across restarts.
- Required confirmed physical counts and explicit shortage/overage acknowledgement before closing cash.
- Added optional product details, prefilled sign-in username after setup, a shop preparation checklist, clearer medicine search and actionable empty account screens.
- Added regression coverage for the recording findings, including real UI stock receiving and saved Rs.5,000 expected / Rs.500 counted reconciliation.

## 2.4.0 — Engineering build, shop acceptance pending

- Added sign-in help explaining existing accounts, preserved records and the absence of a default password.
- Release verification now completes the real owner-setup form and signs in through the real sign-in screen before exercising shop operations. Startup regressions cover setup cancellation, successful first use and existing-account preservation.
- Added instructions for testing a separate Linux practice shop without replacing old shop records.

- Added native Windows/Linux release preparation: Windows Setup, an Ubuntu-compatible Debian installer and a Linux per-user archive, each with checksums. Tag builds prepare a draft only after both platforms and runtime compatibility checks pass.
- Added Linux installation/reinstallation/data-retention checks, explicit package permissions, failed-copy protection, and optional validated Windows app/installer signing before final checksums.
- Made download and first-use instructions platform-specific; corrected obsolete deployment and live-database-copy guidance. Linux update notices now require a Linux package instead of a Windows installer.

- Fixed intermittent Python 3.14 / Qt 6.12 crashes at the end of installer verification. Disposable windows are explicitly destroyed while Qt is running, after background work finishes.

- Fixed Windows cleanup retaining the SQLite database through background-thread connections. Shutdown now drains active work and closes every managed connection; transaction cursors and failed database initialisation also release their handles.

- Fixed disposable installed-app checks leaving temporary log handles open on Windows. Failed windowed checks now return an error report instead of opening an exception dialog; build failures retain stage/error details.

- Shortened the README and daily-use guide; added an exact practice-bill exercise. Replaced technical setup and recovery wording with owner, bill and cash-entry instructions.
- Added automatic Windows test-installer builds for main and pilot review branches, with a single installer download containing Setup, checksum and a short guide. No public release is required for testing.

- Fixed Windows backup restoration failing with `Bad file descriptor`: staged databases now use a writable, non-truncating handle for the required durable flush. Restore still aborts safely if that flush fails.

- Added visible builder credits matching the MIT license and optional background update checks with plain-language release notes, Later/download choices, and a workstation opt-out. Billing remains available offline.

- Made Windows the primary delivery target: per-user installer, default desktop shortcut, installed getting-started guide, Windows development CI, and native install/reinstall/data-retention gates.
- Require a positive functional-check report for windowed executables; installer builds fail if the Setup compiler is unavailable and rebuild packages by default.

- Enforced atomic, durable checkout and return replay; saved original receipt content and exact historical line amounts.
- Added explicit tax review, cash tender validation, scoped manager approvals and counter-specific cash shifts.
- Added tablet/strip/box stock units, pack barcodes, lot prices, counted/block stock, supplier invoices, payments and return credits.
- Simplified customer accounts to name-first identity with optional phone/CNIC, account repayments and auditable corrections.
- Added authenticated TLS local counters with terminal-bound permissions, durable pending operations and local printing.
- Hardened backup, restore, corruption recovery, startup locking and legacy migration safety; aligned financial dates to Pakistan shop time.
- Added recovery-first cashier workflows, focused regression coverage and installed functional smoke. See operator and readiness guides for limitations and physical acceptance steps.

## 2.3.1 — Launch candidate

### Product experience
- Reworked the desktop shell around pharmacy tasks instead of database terminology.
- Added responsive full/compact/mini navigation, consistent table ergonomics and task-focused copy.
- Added a product-grade sign-in surface, visible installed version and About Pharma Khaato information.
- Added pharmacy profile settings for receipt identity, address, phone, licence and tax registration.
- Added five selectable thermal receipt layouts with preview, including Professional 80 mm and Compact 58 mm.
- Simplified staff administration to selected-row actions instead of embedded action buttons.

### Performance
- Added lazy/cache-aware screen navigation and background task execution for slow database/file operations.
- Added bounded inventory/customer/ledger reads, debounced searches and stale-result protection.
- Added exact indexed barcode lookup, FTS-backed product search and query-specific SQLite indexes.
- Reduced SQLite lock waiting so a busy database fails clearly instead of making the counter appear frozen for an extended period.

### Sales, cash and credit correctness
- Corrected physical-drawer accounting so card/Easypaisa/JazzCash sales do not count as cash.
- Added durable customer-credit repayment history with payment method and cash-session attribution.
- Added durable checkout-request lifecycle/idempotency to protect against duplicate sales after uncertain retries.
- Preserved sale-time line values for return/history correctness.
- Added durable held-sale lifecycle and crash recovery.

### Returns & inventory
- Added controlled customer returns/refunds with quantity caps, stock restoration and credit adjustment.
- Added indexed FEFO sellable-stock lookup and expiry filtering.
- Added full-catalog search while keeping initial inventory rendering bounded.

### Reliability & recovery
- Added ordered transactional migrations, duplicate migration-version guard and corrected SQLite trigger parsing.
- Added automatic daily integrity-checked backups with retention.
- Added guarded in-app restore with a safety backup before restore and required application restart.
- Added launch self-checks, isolated demo data, business-flow smoke tests and major-screen GUI smoke tests.
- Added per-data-directory single-instance protection for interactive desktop use.
- Added privacy-conscious support diagnostics bundles that exclude the live database and business exports by default.

### Release engineering
- Added native PyInstaller package smoke testing and SHA-256 release checksums.
- Added a versioned Windows Inno Setup installer path with stable upgrade identity and optional desktop shortcut.
- Expanded PyInstaller hidden-import coverage for all lazy-loaded production screens/services.
- Added full Windows/Linux pull-request compatibility gates alongside the faster development gate.

### Security
- Centralized backend role/action authorization for sensitive business operations.
- Maintained PBKDF2-HMAC-SHA256 credential hashing and persistent login lockout.
- Added production security and support documentation.

### Manual acceptance still required
- Validate the exact thermal printer and paper width.
- Validate the intended barcode scanner.
- Validate any connected cash-drawer workflow.
- Complete one clean-install/rehearsal on the target production workstation before first live use.
