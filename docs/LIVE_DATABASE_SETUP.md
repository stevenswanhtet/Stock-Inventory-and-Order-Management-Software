# Setting up the live database

Every PC running the app (North Dagon, Pathein, Mandalay) connects to **one shared PostgreSQL database in the cloud**. This guide uses a *managed* database, where the provider runs the server, applies security patches and takes daily backups for you. Allow about an hour.

You will need:

* a company card for the provider's monthly bill (a small managed PostgreSQL database costs roughly US$15–30 a month; check the provider's current price);
* one Windows PC (or Mac) with the app installed, for the one-time setup;
* the public IP address of each office's internet connection (search "what is my IP" on a PC at each office).

## 1. Create the database

Either provider works. Pick the **Singapore** region: it is the closest to Myanmar, so the app feels fastest.

### Option A: DigitalOcean (simplest)

1. Sign up at digitalocean.com and create a project.
2. **Create → Databases → PostgreSQL** (latest version). Region **Singapore (SGP1)**. The smallest "Basic" plan is enough to start; you can resize later without losing data.
3. When it is ready, open it and go to **Users & Databases → Add new database**. Name it `ecl_inventory`.
4. **Settings → Trusted sources:** add each office's public IP address. Only those addresses can then reach the database.
5. **Overview → Connection details:** choose **Connection string**, database `ecl_inventory`, user `doadmin`. It looks like:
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
EucalyptusInventoryAdmin.exe setup-live --owner-url "<owner connection>" --write-config
```

(`EucalyptusInventoryAdmin.exe` is the command-line twin of the app, installed alongside it. From the source code it is `python -m ecl_inventory setup-live ...`; on a Mac, `EucalyptusInventory.app/Contents/MacOS/EucalyptusInventory setup-live ...`.)

It asks you to choose the password for the app's **admin** user, then:

* creates all the tables;
* creates the departments (**Ri and Co**, **Eucalyptus**) and the five warehouses (**North Dagon Main** as the official warehouse, **North Dagon Minor 1 and 2**, **Pathein**, **Mandalay**);
* creates a restricted database login called **`ecl_app`** for the app on staff PCs. It can record sales and stock, but it cannot change the database structure, and it cannot edit or delete the audit trail or the stock movement history;
* prints the **connection for staff PCs** and the generated `ecl_app` password. Save the password in a password manager. It is shown only once.

`--write-config` also points this PC at the new database.

## 3. Connect each PC

On each PC, on the sign-in screen click **Database connection settings…** and enter:

| Field | Value |
|---|---|
| Type | PostgreSQL server |
| Server host | the host from the connection string (the part after `@`, before `:`) |
| Port | 25060 on DigitalOcean, 5432 on AWS |
| Database | `ecl_inventory` |
| DB user | `ecl_app` |
| DB password | the `ecl_app` password from step 2 |
| SSL mode | `require` |

Click **Test connection**, then **Save**. Never give staff the owner (`doadmin` / `ecl_owner`) password.

## 4. First sign-in

1. Sign in as **admin**.
2. **Company Settings:** fill in the EOS Distribution address, phone, tax ID and bank details (placeholders are in square brackets) and upload the logo that should appear on invoices.
3. **Warehouses:** replace the placeholder addresses.
4. **Users & Roles:** create a login for each person with the right role. Each salesperson's sales are tracked under their own login.
5. Add products, customers and suppliers, then enter opening stock (**Stock → Receive**).

## Upgrading to a new version of the app

Some new versions change the database structure. After installing the new version on the administrator's PC, run once:

```
EucalyptusInventoryAdmin.exe upgrade-db --owner-url "<owner connection>"
```

Then update the other PCs. A PC with an older version shows "the database has been upgraded for a newer version" and asks to be updated. The local demo database on a single PC upgrades itself automatically.

## Backups

Managed databases take a daily backup automatically and can restore to any point in the last few days. Check the retention setting on the provider's backup page (7 days or more is recommended). For extra safety, download a monthly copy: on DigitalOcean use **Actions → Download** or `pg_dump` with the owner connection.

## Security notes

* **Trusted sources / security group** is the main protection: only the offices' IP addresses can reach the database. If an office's IP address changes (common on home or mobile connections), that office cannot connect until the new address is added.
* If an office has no fixed IP address, or staff need to work from elsewhere, use a VPN (for example Tailscale) instead of opening the database to the whole internet.
* Every PC holds the `ecl_app` password. Role permissions (who may approve, see costs and so on) are enforced by the app. A technically skilled person who extracts that password could bypass them, but could still not alter the audit trail or stock history. For stronger separation, the next step is a small API server between the app and the database. The business logic is already separate (`ecl_inventory/services/`), so this can be added without rewriting the screens.
