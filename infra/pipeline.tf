# Lets the pipeline deploy to the cluster without a stored password: GitHub signs a token for
# each run, and Azure accepts it only from this repository's "azure" environment.

resource "azurerm_user_assigned_identity" "pipeline" {
  name                = "github-pipeline"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  tags                = azurerm_resource_group.main.tags
}

resource "azurerm_federated_identity_credential" "pipeline" {
  name                      = "github-azure-environment"
  user_assigned_identity_id = azurerm_user_assigned_identity.pipeline.id
  issuer                    = "https://token.actions.githubusercontent.com"
  audience                  = ["api://AzureADTokenExchange"]
  # With the numbers, a deleted and re-created account or repository of the same name does
  # not match. See: gh api repos/garcejan/case-study-rag/actions/oidc/customization/sub
  subject = "repo:garcejan@49266300/case-study-rag@1511787129:environment:azure"
}

# Find and use clusters in this resource group. It cannot create, change or delete anything in
# Azure. Inside the cluster it is an administrator.
resource "azurerm_role_assignment" "pipeline" {
  scope                = azurerm_resource_group.main.id
  role_definition_name = "Azure Kubernetes Service Cluster User Role"
  principal_id         = azurerm_user_assigned_identity.pipeline.principal_id
  principal_type       = "ServicePrincipal"
}

output "pipeline_client_id" {
  description = "AZURE_CLIENT_ID in GitHub's environment \"azure\""
  value       = azurerm_user_assigned_identity.pipeline.client_id
}
