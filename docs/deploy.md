# Putting Eidact on a link, for free

What you get at the end: `https://app.eidact.com`, a sign-in page, and your
pilot client's team signing in with their own accounts. It costs nothing:

| Piece | Free from | Why this one |
|---|---|---|
| The server | Oracle Cloud Always Free, an Arm VM in Mumbai or Hyderabad | A real, always-on machine with enough memory for the builds |
| HTTPS and the address | Cloudflare Tunnel | eidact.com is already on Cloudflare; no open ports, no certificates to renew |
| Everything else | Postgres, the app and the worker, all in Docker on the server | Nothing else to sign up for |

Budget about an hour the first time. You need: your laptop, a card (Oracle
checks it but doesn't charge for Always Free), and your Cloudflare login.

---

## 1. Create the server on Oracle Cloud

1. Sign up at **cloud.oracle.com/free**. When it asks for a **home region**,
   choose **India West (Mumbai)** or **India South (Hyderabad)**. You can't
   change this later, and free servers can only be made in the home region.
2. In the console: **Compute › Instances › Create instance**.
   - Image: **Canonical Ubuntu 24.04**.
   - Shape: **Ampere › VM.Standard.A1.Flex**, **2 OCPUs, 12 GB memory**.
     That's the free allowance as of December 2026: check the "Always Free
     eligible" label is showing before you create it.
   - SSH keys: **Generate a key pair for me** and download both keys. Keep
     the private key safe; it's the only way into the server.
   - Boot volume: 100 GB is fine (200 GB in all is free).
3. Create it. If Oracle says **"Out of capacity"**, pick another availability
   domain, or try again later in the day. This is common with free Arm servers.
4. Note the server's **public IP address** from the instance page.

**Two Oracle rules worth knowing**

- Oracle can **stop free servers it thinks are idle** (CPU, network and memory
  all low for a week). A quiet pilot can look idle. The fix is to upgrade the
  account to **Pay As You Go**: free resources stay free, and the idle rule
  stops applying. Set a **budget alert** of ₹100 under Billing the same day, so
  anything you create by mistake is caught at once.
- Oracle changed the free limits without notice in 2026. Read the Always Free
  page before you create anything.

## 2. Install Docker on the server

From your laptop (PowerShell on Windows works):

```bash
ssh -i path\to\ssh-key.key ubuntu@YOUR_SERVER_IP
```

Then on the server:

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu
exit
```

Sign in again so the group change applies. You **don't** need to open any
ports in Oracle's firewall: the tunnel connects outwards, so the server only
needs SSH (open by default).

## 3. Put the code on the server

The simplest way: a private GitHub repository.

```bash
sudo mkdir -p /opt/eidact && sudo chown ubuntu /opt/eidact
git clone https://github.com/YOU/eidact.git /opt/eidact
cd /opt/eidact
```

Or copy it from your laptop: `scp -i key -r eidact-saas ubuntu@IP:/opt/eidact`.

## 4. Configure and start it

```bash
cd /opt/eidact
cp .env.example .env
openssl rand -hex 24              # copy the result (hex: safe inside a URL)
nano .env                        # paste it after POSTGRES_PASSWORD=
docker compose up -d --build
docker compose ps                # db, app and worker should say "running"
curl -s localhost:8000/healthz   # {"ok":true}
```

The first build of the image takes a few minutes on the Arm server.

## 5. Give it the address app.eidact.com

In Cloudflare (dash.cloudflare.com):

1. **Zero Trust › Networks › Tunnels › Create a tunnel**, type
   **Cloudflared**, name it `eidact`.
2. Cloudflare shows install commands containing a long **token**. Copy the
   token only (the part after `--token`). Don't run their install command;
   Docker runs the connector for you.
3. Add a **public hostname**: subdomain `app`, domain `eidact.com`,
   service **HTTP** and URL **`app:8000`**. Save.
4. On the server, paste the token into `.env` after `CLOUDFLARE_TUNNEL_TOKEN=`, then:

```bash
docker compose --profile tunnel up -d
```

Open **https://app.eidact.com**. You should see the sign-in page. Cloudflare
handles the certificate; nothing to renew. Menu names in Cloudflare move now
and then; if one isn't where this says, search their docs for "create a
tunnel dashboard".

## 6. Create the client and the first accounts

There are no accounts on a new server, and no demo passwords. Make them on purpose:

```bash
docker compose exec app python -m eidact.admin create-client wellness "Wellness Forever"
docker compose exec app python -m eidact.admin create-user wellness athul@eidact.com "Athul Viswam" admin
```

It prints a temporary password. Sign in with it; you'll be asked to choose
your own. From then on, add people from **Team and access** in the app: each
gets a temporary password, shown once, that you send them separately from the link.

| Role | Can |
|---|---|
| planner | approve up to ₹5L, send bigger plays up, answer questions |
| manager | approve up to ₹25L, upload files, see the team and rules |
| store_manager | their own store's tasks and numbers only (needs a store code) |
| viewer | see everything, change nothing |
| admin | add and remove people, upload files, run builds |

## 7. Load the data

As admin or manager: **Files and builds**, upload each Excel file (names must
match the list on the page), then **Run a build now**. The first build takes
about a minute on the demo data. After that, a build runs every night at
02:30 IST by itself, and any time you press the button.

To show a prospect the demo instead of real data, make a separate client:

```bash
docker compose exec app python -m eidact.admin create-client demo "Demo Retail Co."
docker compose exec app python -m eidact.admin create-user demo you@eidact.com "Your name" manager
docker compose exec app python -m eidact.admin load-demo-files demo
```

## 8. Backups: do this the same day

```bash
chmod +x /opt/eidact/scripts/backup.sh
sudo mkdir -p /opt/eidact-backups && sudo chown ubuntu /opt/eidact-backups
crontab -e        # add the line below
15 3 * * * /opt/eidact/scripts/backup.sh >> /opt/eidact-backups/backup.log 2>&1
```

That keeps 14 days of the database and the uploaded files on the server.
Copy them off it at least weekly, from your laptop:

```bash
scp -i key -r ubuntu@IP:/opt/eidact-backups C:\eidact-backups
```

Restoring, if the server is ever lost: new server, steps 2 to 5, then

```bash
docker compose exec -T db pg_restore -U eidact -d eidact --clean < db-DATE.dump
docker compose exec -T worker sh -c 'cd /data && tar xzf -' < files-DATE.tar.gz
docker compose exec app python -m eidact.admin build wellness
```

## Everyday commands

```bash
docker compose logs -f app worker                 # what's happening
git pull && docker compose up -d --build          # deploy a new version
docker compose exec app python -m eidact.admin list
docker compose exec app python -m eidact.admin reset-password someone@client.com
docker compose exec app python -m eidact.admin deactivate someone@client.com
```

Database changes apply themselves on start (`migrations/`), and decisions,
accounts and files survive every update.

---

## What's switched on in production

`EIDACT_ENV=production` (the default in the Docker image) changes these, and
each defaults to the safe value, so a deploy that forgets a setting fails closed:

| | Laptop | Production |
|---|---|---|
| Session cookie only over HTTPS | off | **on** |
| Demo client with known passwords | on | **off** |
| Demo logins on the sign-in page | on | **off** |
| `/api/docs` API explorer | on | **off** |

Always on: passwords stored as salted hashes, only a hash of each session
token stored, 8 wrong passwords per account in 15 minutes locks sign-in for
that account, new people must replace their temporary password, security
headers (no framing, strict content policy, HSTS), every query filtered by the
signed-in person's client, the database and app reachable only from inside the
server, and the app running as a non-root user.

## What this is not yet

Say these to a client before they ask.

- **One server.** If it fails, the app is down until a new one is restored
  from backup, about an hour. Fine for a pilot, not for a replenishment run
  that buying depends on at 6am. The next step is managed Postgres and two app
  servers.
- **Free hosting.** Oracle's free tier comes with no uptime promise and can
  change. Move to a paid server in Mumbai (AWS, DigitalOcean) before a client
  pays you.
- **No "forgot password" email.** An admin resets it in the app. Email
  needs a sending service; that's the next small piece.
- **No single sign-on** with the client's Microsoft or Google accounts yet.
- **One database for all clients**, separated by client in every query and
  tested. A client who wants their own server gets their own copy of this
  setup, unchanged.
