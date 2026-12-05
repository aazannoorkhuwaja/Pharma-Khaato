# Update to 2.5.3

For shops using **2.5.2**, **2.5.1** or **2.5.0**. Your sales, stock, customer dues, staff accounts, settings and backups are kept. 2.5.3 does not change the shop database.

## Before you start

1. Finish or hold every bill and close the open shifts.
2. Choose **Settings → Create Backup Now**. Copy the newest backup to a USB drive or another computer.
3. With more than one counter, update the **main shop computer first**, then each counter. Counters on 2.5.2 or 2.5.1 keep working with a main computer on 2.5.3 while you go round them.
4. Close Pharma Khaato on the computer you are updating.

## The easy way: from inside the app

Pharma Khaato checks for updates by itself after sign-in when the computer has internet. You can also check now:

1. Open **About Pharma Khaato → Check for Updates**.
2. Read what is fixed, then choose **Download Verified Update**. The app downloads the installer for your computer and checks it.
3. Choose **Start Installer** (Windows Setup or the Ubuntu software installer) and follow the steps. On other Linux desktops choose **Open Verified Archive** and follow *Other Linux desktops* below.

**Ubuntu: Start Installer does nothing?** In 2.5.2 and 2.5.3 the app saves the update in a private temporary folder that Ubuntu's App Center cannot open, so nothing appears. The downloaded file is still good. Open Terminal (Ctrl+Alt+T), paste this one command and press Enter. It asks for this computer's password, closes Pharma Khaato, installs 2.5.3 and opens Pharma Khaato again:

```bash
sudo -v && { pkill -x 'pharma[-_]khaato'; sleep 1; sudo apt install -y "$(ls -t /tmp/pharma-update-*/Pharma-Khaato-2.5.3-linux-amd64.deb | head -n 1)" && setsid -f pharma-khaato >/dev/null 2>&1; }
```

If it says the file is missing (for example after a restart), use *Ubuntu or Linux Mint* below. From the next update on, the app shows its own one-line command instead.

Version **2.5.0** shows the update notice but does not download it itself: choose **Open Update Download** and follow the steps for your computer below.

## Windows 10 or 11

1. From the [2.5.3 release](https://github.com/aazannoorkhuwaja/Pharma-Khaato/releases/tag/v2.5.3), download `Pharma-Khaato-2.5.3-Setup-Windows-x64.exe` and `Pharma-Khaato-2.5.3-Setup-Windows-x64.exe.sha256` into the same folder.
2. Optional check: in that folder run PowerShell:

   ```powershell
   $file = 'Pharma-Khaato-2.5.3-Setup-Windows-x64.exe'
   $expected = ((Get-Content "$file.sha256" -Raw).Trim() -split '\s+')[0]
   if ((Get-FileHash $file -Algorithm SHA256).Hash -ne $expected) { throw 'Checksum mismatch' }
   ```

3. Double-click the Setup file and keep the suggested installation folder. Setup replaces the program only; shop records in your Windows account stay where they are. If Windows warns about an unsigned installer, use only the file from the official release page, checked as above.

## Ubuntu or Linux Mint (.deb)

Download `Pharma-Khaato-2.5.3-linux-amd64.deb` and its `.sha256` file from the [2.5.3 release](https://github.com/aazannoorkhuwaja/Pharma-Khaato/releases/tag/v2.5.3), then open a terminal in that folder:

```bash
sha256sum -c Pharma-Khaato-2.5.3-linux-amd64.deb.sha256 &&
  sudo apt install ./Pharma-Khaato-2.5.3-linux-amd64.deb
```

You can also double-click the `.deb` and choose **Install** or **Upgrade**. Shop records in your home folder are kept.

## Other Linux desktops (.tar.gz)

Use this only if you installed 2.5.x from the `.tar.gz` file:

```bash
sha256sum -c Pharma-Khaato-2.5.3-linux-x86_64.tar.gz.sha256 &&
  tar -xzf Pharma-Khaato-2.5.3-linux-x86_64.tar.gz
```

Open the extracted folder and run `./install.sh`. It replaces the app in `~/.local/share/pharma-khaato/app` and keeps shop records.

## After updating

1. Open Pharma Khaato from Start (Windows) or the applications menu, or run `pharma-khaato` (Ubuntu).
2. Sign in with your usual account. **About Pharma Khaato** should say **2.5.3**.
3. Check that your last receipt, stock and customer dues are there, then choose **Create Backup Now** again.

**Shop network counters.** Since 2.5.2, a counter named **local** cannot sign in to the main computer, because that name belongs to the main computer's own drawer. On that counter open **Shop Computers**, change **This counter's name** (for example to `Counter-2`) and connect again.

## If something goes wrong

- **The app does not open or a record looks wrong:** stop selling on that computer and contact support with the app version and the exact message. Do not delete the data folder.
- **Going back to 2.5.2:** install the [2.5.2 release](https://github.com/aazannoorkhuwaja/Pharma-Khaato/releases/tag/v2.5.2) over 2.5.3. 2.5.3 does not change the database, so your records still open, including sales made on 2.5.3.
- **Coming from 2.5.0:** the update also applies 2.5.1's database update (exact money storage). To return to 2.5.0, restore the backup you made before updating.

[What changed in 2.5.3](releases/2.5.3.md) · [Update to 2.5.2](UPGRADE_2_5_2.md) · [Upgrade from 2.5.0 to 2.5.1](UPGRADE_2_5_1.md) · [Support](../SUPPORT.md)
