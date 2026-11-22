# Aba platform — staging setup, step by step

Target: Pixel Media's AWS account, sample data only.

| Piece | Region | Why |
| --- | --- | --- |
| API + PostgreSQL on EC2 | af-south-1 (Cape Town) | Holds all rider data; closest region to Ghana |
| Web app + staff sign-in (Amplify, Cognito) | eu-west-2 (London) | Amplify Hosting isn't offered in Cape Town; Cognito holds staff emails only |

Run each step, check its **Expect** line, and stop at the first mismatch.
Commands marked **[Mac]** run on your machine; **[server]** run on the EC2 instance over SSH.

Values you'll fill in along the way:

```bash
export GH_OWNER=your-github-user-or-org      # GitHub owner of the repo
export MYIP=$(curl -s https://checkip.amazonaws.com)/32
```

---

## Step 1 — Turn on the Cape Town region [Mac]

Cape Town is an opt-in region.

```bash
AWS_PROFILE=eric-cli aws account get-region-opt-status --region-name af-south-1
AWS_PROFILE=eric-cli aws account enable-region --region-name af-south-1   # only if not ENABLED
```

**Expect:** `"RegionOptStatus": "ENABLED"`. Enabling can take a few minutes; re-run the first command until it says ENABLED.

## Step 2 — Project IAM user `aba-manager` [Mac]

```bash
AWS_PROFILE=eric-cli aws iam create-user --user-name aba-manager
AWS_PROFILE=eric-cli aws iam attach-user-policy --user-name aba-manager \
  --policy-arn arn:aws:iam::aws:policy/AdministratorAccess
AWS_PROFILE=eric-cli aws iam create-access-key --user-name aba-manager
aws configure --profile aba-manager      # paste the key + secret; region af-south-1; output json
AWS_PROFILE=aba-manager aws sts get-caller-identity
```

**Expect:** the last command prints an ARN ending in `user/aba-manager`. Note the 12-digit `Account` value:

```bash
export ACCOUNT_ID=$(AWS_PROFILE=aba-manager aws sts get-caller-identity --query Account --output text)
```

## Step 3 — GitHub repo [Mac]

Create an empty **private** repo `aba-platform` on GitHub (no README), then:

```bash
unzip aba-platform.zip && cd aba-platform
git remote add origin git@github.com:$GH_OWNER/aba-platform.git
git push -u origin main
```

**Expect:** `main -> main`, and the repo shows `backend/`, `web/`, `deploy/`, `docs/`.

## Step 4 — SSH key and security group [Mac]

```bash
export AWS_PROFILE=aba-manager AWS_REGION=af-south-1

aws ec2 create-key-pair --key-name aba-api --key-type ed25519 \
  --query KeyMaterial --output text > ~/.ssh/aba-api.pem
chmod 400 ~/.ssh/aba-api.pem

VPC_ID=$(aws ec2 describe-vpcs --filters Name=is-default,Values=true --query 'Vpcs[0].VpcId' --output text)
SG_ID=$(aws ec2 create-security-group --group-name aba-api --description "Aba API" \
  --vpc-id $VPC_ID --query GroupId --output text)
aws ec2 authorize-security-group-ingress --group-id $SG_ID --protocol tcp --port 22  --cidr $MYIP
aws ec2 authorize-security-group-ingress --group-id $SG_ID --protocol tcp --port 80  --cidr 0.0.0.0/0
aws ec2 authorize-security-group-ingress --group-id $SG_ID --protocol tcp --port 443 --cidr 0.0.0.0/0
echo $VPC_ID $SG_ID
```

**Expect:** a `vpc-…` and `sg-…` id. If `VPC_ID` is `None`, the region has no default VPC: run `aws ec2 create-default-vpc` and repeat.

## Step 5 — Launch the instance [Mac]

```bash
AMI=$(aws ssm get-parameter \
  --name /aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id \
  --query Parameter.Value --output text)

INSTANCE_ID=$(aws ec2 run-instances --image-id $AMI --instance-type t3.small \
  --key-name aba-api --security-group-ids $SG_ID \
  --block-device-mappings 'DeviceName=/dev/sda1,Ebs={VolumeSize=30,VolumeType=gp3,Encrypted=true}' \
  --metadata-options HttpTokens=required \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=aba-api},{Key=Project,Value=aba}]' \
  --query 'Instances[0].InstanceId' --output text)
aws ec2 wait instance-running --instance-ids $INSTANCE_ID

ALLOC_ID=$(aws ec2 allocate-address --domain vpc --query AllocationId --output text)
aws ec2 associate-address --instance-id $INSTANCE_ID --allocation-id $ALLOC_ID
EIP=$(aws ec2 describe-addresses --allocation-ids $ALLOC_ID --query 'Addresses[0].PublicIp' --output text)
echo $INSTANCE_ID $EIP
```

**Expect:** an `i-…` id and a public IP. Keep `$EIP`.

## Step 6 — SSH alias [Mac]

Add to `~/.ssh/config`:

```
Host aba-api
    HostName <EIP from step 5>
    User ubuntu
    IdentityFile ~/.ssh/aba-api.pem
    IdentitiesOnly yes
```

```bash
ssh aba-api 'lsb_release -ds'
```

**Expect:** `Ubuntu 24.04… LTS`.

## Step 7 — DNS for the API [Mac]

```bash
ZONE_ID=$(aws route53 list-hosted-zones-by-name --dns-name abatransport.app \
  --query 'HostedZones[0].Id' --output text | cut -d/ -f3)
aws route53 change-resource-record-sets --hosted-zone-id $ZONE_ID --change-batch "{
  \"Changes\":[{\"Action\":\"UPSERT\",\"ResourceRecordSet\":{
    \"Name\":\"api.abatransport.app\",\"Type\":\"A\",\"TTL\":300,
    \"ResourceRecords\":[{\"Value\":\"$EIP\"}]}}]}"
dig +short api.abatransport.app
```

**Expect:** `dig` prints `$EIP` (allow a minute or two). If `ZONE_ID` is empty, the zone lives in another AWS account: run the same command there with that account's profile.

## Step 8 — Bootstrap the server [server]

```bash
scp ~/aba-platform/deploy/bootstrap-ec2.sh aba-api:~
ssh -t aba-api "bash bootstrap-ec2.sh git@github.com:$GH_OWNER/aba-platform.git"
```

The script stops once to show a deploy key. In GitHub: repo → **Settings → Deploy keys → Add deploy key**, paste it, leave write access **off**, save, then press Enter in the terminal.

**Expect:** it ends with `Next: edit /srv/aba/aba.env, run deploy/deploy.sh, then: sudo certbot …`.

Keep the server terminal for Step 13.

## Step 9 — Amplify service role [Mac]

```bash
export AWS_PROFILE=aba-manager AWS_REGION=eu-west-2

aws iam create-role --role-name aba-amplify-backend --assume-role-policy-document '{
  "Version":"2012-10-17","Statement":[{"Effect":"Allow",
  "Principal":{"Service":"amplify.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
aws iam attach-role-policy --role-name aba-amplify-backend \
  --policy-arn arn:aws:iam::aws:policy/service-role/AmplifyBackendDeployFullAccess

cd ~/aba-platform/web && npm ci && npx aws-cdk@2 bootstrap aws://$ACCOUNT_ID/eu-west-2
```

**Expect:** `Environment aws://…/eu-west-2 bootstrapped` (or "no changes").

## Step 10 — Connect the web app in Amplify [AWS console]

The GitHub connection is easiest in the console:

1. Switch the console region to **Europe (London)**. Open **Amplify → Create new app → GitHub**, then authorize and pick `aba-platform`, branch `main`.
2. Tick **My app is a monorepo** and enter `web` as the root directory.
3. Under **Service role**, choose `aba-amplify-backend`.
4. Save and deploy. The first build fails if the environment variables aren't set yet; that's fine.

Back on the Mac, record the app id:

```bash
APP_ID=$(aws amplify list-apps --query "apps[?name=='aba-platform'].appId" --output text); echo $APP_ID
```

## Step 11 — Amplify variables, rewrites and domain [Mac]

```bash
aws amplify update-app --app-id $APP_ID \
  --environment-variables AMPLIFY_MONOREPO_APP_ROOT=web,VITE_AUTH_MODE=cognito,VITE_API_BASE=https://api.abatransport.app \
  --custom-rules '[{"source":"</^[^.]+$|\\.(?!(css|gif|ico|jpg|js|png|txt|svg|woff|woff2|ttf|map|json|webp)$)([^.]+$)/>","target":"/index.html","status":"200"}]'

aws amplify start-job --app-id $APP_ID --branch-name main --job-type RELEASE
# wait for the build (watch it in the console), then:
aws amplify create-domain-association --app-id $APP_ID --domain-name abatransport.app \
  --sub-domain-settings prefix=admin,branchName=main
```

**Expect:** the build is green. `https://main.$APP_ID.amplifyapp.com` shows the Aba sign-in page. `admin.abatransport.app` turns **Available** after about 15–30 minutes.

## Step 12 — Read the Cognito ids [Mac]

```bash
POOL_ID=$(aws cognito-idp list-user-pools --max-results 20 \
  --query "UserPools[?contains(Name, 'amplifyAuthUserPool')].Id | [0]" --output text)
CLIENT_ID=$(aws cognito-idp list-user-pool-clients --user-pool-id $POOL_ID \
  --query 'UserPoolClients[0].ClientId' --output text)
echo $POOL_ID $CLIENT_ID
```

**Expect:** `eu-west-2_…` and a 26-character client id.

## Step 13 — Configure and deploy the API [server]

```bash
ssh aba-api
sudo nano /srv/aba/aba.env
#   ABA_COGNITO_USER_POOL_ID=<POOL_ID>
#   ABA_COGNITO_APP_CLIENT_ID=<CLIENT_ID>
#   ABA_CORS_ORIGINS=https://admin.abatransport.app,https://main.<APP_ID>.amplifyapp.com
sudo bash /srv/aba/app/deploy/deploy.sh
```

**Expect:** `{"ok":true,"env":"staging"} — deployed <commit>`.

If it fails: `sudo journalctl -u aba-api -n 50 --no-pager`.

## Step 14 — HTTPS for the API [server]

```bash
sudo certbot --nginx -d api.abatransport.app --agree-tos -m you@pixelmediasolutions.com --redirect -n
curl -s https://api.abatransport.app/api/health
```

**Expect:** `{"ok":true,"env":"staging"}` over HTTPS.

## Step 15 — Sample data and staff accounts [server, then Mac]

On the server:

```bash
sudo -u aba -H bash -c 'set -a; source /srv/aba/aba.env; set +a; cd /srv/aba/app/backend; \
  /srv/aba/venv/bin/python -m app.seed'
sudo -u aba -H bash -c 'set -a; source /srv/aba/aba.env; set +a; cd /srv/aba/app/backend; \
  /srv/aba/venv/bin/python -m app.cli add-staff you@pixelmediasolutions.com "Eric Obiri" super_admin'
```

The seed already includes sample staff (e.g. `efua.asante@abatransport.app`, dispatcher). To sign in as one of them, create the same email in Cognito.

On the Mac, create the Cognito login for each staff email:

```bash
aws cognito-idp admin-create-user --user-pool-id $POOL_ID --username you@pixelmediasolutions.com \
  --user-attributes Name=email,Value=you@pixelmediasolutions.com Name=email_verified,Value=true \
  --desired-delivery-mediums EMAIL
```

**Expect:** an invite email with a temporary password. Sign in at `https://admin.abatransport.app` and set your own password; the dispatch screen loads with Accra sample rides.

## Updating later

```bash
git push                                            # [Mac] web app redeploys automatically
ssh aba-api 'sudo bash /srv/aba/app/deploy/deploy.sh'   # API: pull → migrate → restart
```

## Troubleshooting quick reference

| Symptom | Check |
| --- | --- |
| Web shows "No active staff account" | The email exists in Cognito but not in the API: run `app.cli add-staff` |
| Web shows "Request failed (0)" or CORS errors | `ABA_CORS_ORIGINS` in `/srv/aba/aba.env` matches the exact web URL; redeploy |
| API 502 from nginx | `sudo systemctl status aba-api` and `journalctl -u aba-api -n 50` |
| Amplify build fails at `ampx pipeline-deploy` | Service role attached (Step 9/10) and CDK bootstrapped in eu-west-2 |
| `git pull` asks for a password | The deploy key is missing or the remote is HTTPS; it must be `git@github.com:…` |
| Certbot fails | `dig api.abatransport.app` must return the Elastic IP, and port 80 must be open |


## Step 13 — Rider app demo on book.abatransport.app

The rider app is part of the same Amplify build; it answers on any `book.` host. On the API server, add the new
settings, then deploy (the deploy runs the new database migration):

```bash
ssh aba-api
sudo -u aba nano /srv/aba/aba.env
#   ABA_RIDER_TOKEN_SECRET=<64+ random characters: python3 -c "import secrets; print(secrets.token_urlsafe(64))">
#   ABA_CORS_ORIGINS=...existing...,https://book.abatransport.app
#   ABA_SIMULATE_FLEET=true        (staging demo: moves the sample vans)
sudo bash /srv/aba/app/deploy/deploy.sh
```

Add the subdomain to the Amplify app (list **every** prefix; the call replaces the list) [Mac]:

```bash
aws amplify update-domain-association --app-id $APP_ID --domain-name abatransport.app \
  --sub-domain-settings prefix=admin,branchName=main prefix=book,branchName=main
```

Then sign in to `admin.abatransport.app` as a super admin → **Settings → Rider app demo** → tick
**Auto-dispatch rider requests**.

**Expect:** `book.abatransport.app` shows "Book a ride to your care". Sign in with `024 555 0142` (the code is shown on
screen on staging), pick a hospital, choose **Now**, and request: a wheelchair van is assigned within a few seconds
and drives to the pickup on the map. The same booking appears in Dispatch.
