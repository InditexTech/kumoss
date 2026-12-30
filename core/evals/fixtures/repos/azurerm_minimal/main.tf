resource "azurerm_resource_group" "main" {
  name     = "rg-billing-${var.environment}"
  location = var.location
}
