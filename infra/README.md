# The AKS cluster

Two small nodes in Sweden Central, sized for an Azure free trial. The cluster uses credit while it exists: about $5 a day. Create it before a demo and remove it afterwards.

You need [Terraform](https://developer.hashicorp.com/terraform/install), the [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) and `az login`. On a new subscription, register the services once:

```bash
for p in Compute ContainerService Network; do az provider register --namespace Microsoft.$p; done
```

Create the cluster. Terraform shows what it will create and asks first:

```bash
export ARM_SUBSCRIPTION_ID=$(az account show --query id --output tsv)
terraform -chdir=infra init
terraform -chdir=infra apply
```

Add it to `kubectl`:

```bash
az aks get-credentials --resource-group rg-o2-stores --name o2-stores
```

The app needs its model settings again in each new cluster, see [the main README](../README.md#run-it-on-kubernetes). Use `--context o2-stores` there.

## Password

The public address asks for a login before anything reaches the app. The name is `o2`. The password is not in this repository: the cluster keeps only its hash, in the Secret `login`. Without that Secret the proxy does not start.

Set it in each new cluster before the first deployment. The first command waits for you to type the password:

```bash
read -rs PASSWORD
```

```bash
kubectl --context o2-stores apply -f deploy/base/namespace.yaml
```

```bash
kubectl --context o2-stores -n o2-assistant create secret generic login --from-literal=hash="$(docker run --rm -i caddy:2.11.9-alpine caddy hash-password <<<"$PASSWORD")"
```

To change it later, delete the Secret, create it again and restart the proxy:

```bash
kubectl --context o2-stores -n o2-assistant rollout restart deployment/https
```

## Remove the cluster

This removes everything in it. The empty resource group and the pipeline's identity stay, because they are free:

```bash
terraform -chdir=infra apply -var cluster=false
```

## Deployment from GitHub

After a merge to `master`, the pipeline deploys the new image if the cluster is running, asks it real questions, and puts the previous image back if that fails. The questions also count towards the limits of your model.

GitHub signs in with a short-lived token, see [pipeline.tf](pipeline.tf). Its environment `azure` accepts only `master` and holds four secrets: the identifiers `AZURE_CLIENT_ID`, `AZURE_TENANT_ID` and `AZURE_SUBSCRIPTION_ID`, and `LOGIN` with the app's login as `name:password`.

## Where Terraform keeps its record

It is in `infra/terraform.tfstate`, on this computer only, and git ignores it because it holds the cluster's admin key. If the file is lost, delete the resource group `rg-o2-stores` instead.
