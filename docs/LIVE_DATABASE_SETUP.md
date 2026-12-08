# Setting up the live database

Every PC running the app (North Dagon, Pathein, Mandalay) connects to **one shared PostgreSQL database in the cloud**. This guide uses a *managed* database, where the provider runs the server, applies security patches and takes daily backups for you. Allow about an hour.

This is the short technical version. **[Deployment-Guide.pdf](Deployment-Guide.pdf)** explains the same steps for a non-technical administrator, together with security, backups, resilience and checklists.

You will need:

* a company card for the provider's monthly bill (a small managed PostgreSQL database costs roughly US$15–30 a month; check the provider's current price);
* one Windows PC (or Mac) with the app installed, for the one-time setup;
* optionally, the fixed public IP address of each office, if you want to allow only those (see Security notes).

## 1. Create the database

Either provider works. Pick the **Singapore** region: it is the closest to Myanmar, so the app feels fastest.

### Option A: DigitalOcean (simplest)

1. Sign up at digitalocean.com and create a project.
2. **Create → Databases → PostgreSQL** (latest version). Region **Singapore (SGP1)**. The smallest "Basic" plan is enough to start; you can resize later without losing data.
3. When it is ready, open it and go to **Users & Databases → Add new database**. Name it `ecl_inventory`.
4. Still in **Users & Databases**, **Add new user** `ecl_app`. Save the password DigitalOcean generates: staff PCs use it. (Creating it here, rather than letting the setup command create it, lets DigitalOcean's connection pool use it and lets you reset it with one click.)
5. **Settings → Trusted sources:** either add each office's fixed IP address (only those can then connect), or leave it empty so staff can connect from anywhere, protected by TLS and the long `ecl_app` password. See Security notes.
6. **Settings → Maintenance window:** choose a time outside office hours (UTC; Myanmar is UTC+6:30).
7. **Overview → Connection details:** choose **Connection string**, database `ecl_inventory`, user `doadmin`. It looks like:
   `postgresql://doadmin:AVNS_xxxx@db-postgresql-sgp1-12345-do-user-1.b.db.ondigitalocean.com:25060/ecl_inventory?sslmode=require`
   This is the **owner connection**. Keep it secret: only the administrator uses it, and only for setup and upgrades.

### Option B: Amazon Web Services (RDS)

1. In the AWS console choose region **Asia Pacific (Singapore)**, then **RDS → Create database → PostgreSQL**. Template **Free tier** or **Production** as budget allows; a `db.t4g.micro` or `small` instance is enough to start.
2. Set the master username (e.g. `ecl_owner`) and a strong password. Initial database name: `ecl_inventory`. Turn on automated backups (7 days or more).
3. **Public access: Yes**, and in the database's **security group** allow port 5432 only from each office's IP address.
4. Your owner connection is:
   `postgresql://ecl_owner:<password>@<endpoint>.ap-southeast-1.rds.amazonaws.com:5432/ecl_inventory?sslmode=require`

## 2. Prepare the database (one time)

On the administrator's PC, open a Command Prompt in the folder where the app is installed (for example `C:\Program Files\EucalyptusInventory`) and run:

```
EucalyptusInventoryAdmin.exe setup-live --owner-url "<owner connection>" --app-password "<ecl_app password>"
```

On AWS, or if you did not create `ecl_app` in the console, leave out `--app-password` and a random one is generated. Add `--write-config` to point this PC at the database directly (port 25060); with a connection pool, set the PC up as in step 4 instead.

(`EucalyptusInventoryAdmin.exe` is the command-line twin of the app, installed alongside it. From the source code it is `python -m ecl_inventory setup-live ...`; on a Mac, `EucalyptusInventory.app/Contents/MacOS/EucalyptusInventory setup-live ...`.)

It asks you to choose the password for the app's **admin** user, then:

* creates all the tables;
* creates the departments (**Ri and Co**, **Eucalyptus**) and the five warehouses (**North Dagon Main** as the official warehouse, **North Dagon Minor 1 and 2**, **Pathein**, **Mandalay**);
* restricts the database login **`ecl_app`** (creating it if needed) for the app on staff PCs. It can record sales and stock, but it cannot change the database structure, edit or delete the audit trail or the stock movement history, or rewrite issued invoices and payments;
* prints the **connection for staff PCs**. If it generated the `ecl_app` password, save it in a password manager: it is shown only once. If it prints *ecl_app already exists and this login may not change its password*, that is normal when `ecl_app` was made in the console: the console's password stays.

## 3. Connection pool (DigitalOcean, recommended)

The 1 GiB plan allows about 22 connections at once, and each running app keeps 1–5 open. With more than about 8 PCs, put a pool in front:

1. Cluster → **Connection pools → Create a connection pool**: name `ecl_pool`, database `ecl_inventory`, mode **Transaction** (it cannot be changed later), size **15**, user `ecl_app` (or *inbound user*).
2. Its connection details give the pool's host, port **25061** and database name `ecl_pool`. Staff PCs use these.

The app works in transaction mode: it does not use prepared statements on the server, and the dashboard's read-only mode is set per transaction.

## 4. Connect each PC

On each PC, on the sign-in screen click **Database connection settings…** and enter:

| Field | Value |
|---|---|
| Type | PostgreSQL server |
| Server host | the pool's host (or the host from the connection string, the part after `@`, before `:`) |
| Port | 25061 for the DigitalOcean pool; 25060 direct on DigitalOcean; 5432 on AWS |
| Database | `ecl_pool` (the pool name), or `ecl_inventory` when connecting directly |
| DB user | `ecl_app` |
| DB password | the `ecl_app` password |
| SSL mode | `require` |

Click **Test connection**, then **Save**. Never give staff the owner (`doadmin` / `ecl_owner`) password.

## 5. First sign-in

1. Sign in as **admin**.
2. **Company Settings:** fill in the EOS Distribution address, phone, tax ID and bank details (placeholders are in square brackets) and upload the logo that should appear on invoices.
3. **Warehouses:** replace the placeholder addresses.
4. **Users & Roles:** create a login for each person with the right role. Each salesperson's sales are tracked under their own login.
5. Add products, customers and suppliers, then enter opening stock (**Stock → Receive**).

## Upgrading to a new version of the app

Some new versions change the database structure. After installing the new version on the administrator's PC, sign in: the app shows *Database upgrade needed*. Click **Upgrade now (administrator)…**, paste the owner connection, tick the backup box and click **Upgrade** (the connection is used once and not saved). Or run once from the command line:

```
EucalyptusInventoryAdmin.exe upgrade-db --owner-url "<owner connection>"
```

Take a backup first. Then update the other PCs the same day. A PC with an older version shows "the database has been upgraded for a newer version" and asks to be updated. The local demo database on a single PC upgrades itself automatically.

## If a PC with the app is lost, or someone who knew the password leaves

Give `ecl_app` a new password the same day, then enter it on every PC (**Database connection settings…**):

* DigitalOcean: **Users & Databases → ecl_app → Reset password** (keeps the pool in step).
* Elsewhere: `EucalyptusInventoryAdmin.exe new-app-password --owner-url "<owner connection>"` prints a new random password (or give one with `--app-password`).

Disable the person's app login in **Users & Roles** and check the Audit Log.

## Backups

Managed databases take a daily backup automatically and can restore to any point in the last few days (DigitalOcean: 7 days; a restore creates a new cluster with a new host name). Also keep your own copy: once a month and before every upgrade, back up `ecl_inventory` with pgAdmin (*Backup…*, Custom format) or `pg_dump -Fc` using the owner connection, store it encrypted in two places, and test a restore every three months. The Deployment Guide has the steps.

## Security notes

* **Trusted sources / security group** limited to fixed office IP addresses is the strongest setting: nobody else can even reach the database. If an office's IP address changes (common without a fixed-IP contract), that office cannot connect until the new address is added. Staff working elsewhere then need a VPN (for example Tailscale).
* **Open to the internet** (no trusted sources) lets staff connect from anywhere. The connection is still encrypted and the `ecl_app` password is long and random, but anyone can try to connect, so the password must be guarded: disk encryption and a sign-in password on every PC (on Windows the saved connection is also encrypted per Windows user; on a Mac it is plain text in the settings file), and a new password whenever a PC is lost.
* Every PC holds the `ecl_app` password. Role permissions (who may approve, see costs and so on) are enforced by the app. A technically skilled person who extracts that password could bypass them, but could still not alter the audit trail or stock history. For stronger separation, the next step is a small API server between the app and the database. The business logic is already separate (`ecl_inventory/services/`), so this can be added without rewriting the screens.
