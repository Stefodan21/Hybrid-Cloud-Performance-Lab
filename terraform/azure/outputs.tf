output "azure_vm_scale_set_name" {
  description = "Name of the Azure Linux VM scale set."
  value       = azurerm_linux_virtual_machine_scale_set.app.name
}

output "azure_vm_scale_set_id" {
  description = "Resource ID of the Azure Linux VM scale set."
  value       = azurerm_linux_virtual_machine_scale_set.app.id
}

output "azure_load_balancer_public_ip_id" {
  description = "Public IP resource ID attached to the Azure load balancer."
  value       = azurerm_public_ip.appip.id
}