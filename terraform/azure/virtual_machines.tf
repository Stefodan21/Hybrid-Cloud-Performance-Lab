resource "azurerm_linux_virtual_machine_scale_set" "app" {
  name                = "vmssvmsstradingeastus001"
  resource_group_name = var.resource_group_name
  location            = var.region
  sku                 = "Standard_A2_v2"
  instances           = 3
  admin_username      = var.admin_username
  upgrade_mode        = "Manual"
  tags                = var.tags

  disable_password_authentication = true

  admin_ssh_key {
    username   = var.admin_username
    public_key = tls_private_key.vm_key.public_key_openssh
  }

  source_image_reference {
    publisher = "RedHat"
    offer     = "RHEL"
    sku       = "9-LVM"
    version   = "latest"
  }

  os_disk {
    storage_account_type = "Standard_LRS"
    caching              = "ReadWrite"
  }

  network_interface {
    name    = "nicvmsstradingeastus001"
    primary = true

    ip_configuration {
      name                                   = "ipconfigvmsstradingeastus001"
      primary                                = true
      subnet_id                              = azurerm_subnet.app.id
      load_balancer_backend_address_pool_ids = [azurerm_lb_backend_address_pool.appbackendpool.id]
    }
  }

  extension {
    name                       = "vmssextension001"
    publisher                  = "Microsoft.Azure.Extensions"
    type                       = "CustomScript"
    type_handler_version       = "2.1"
    auto_upgrade_minor_version = true

    settings = <<SETTINGS
      {
        "fileUris": [
          "https://raw.githubusercontent.com/Stefodan21/fedora-bootstrap-suite/main/bootstrap.sh",
          "https://raw.githubusercontent.com/Stefodan21/fedora-bootstrap-suite/main/packagebootstrap.sh",
          "https://raw.githubusercontent.com/Stefodan21/fedora-bootstrap-suite/main/networkbootstrap.sh",
          "https://raw.githubusercontent.com/Stefodan21/fedora-bootstrap-suite/main/databasebootstrap.sh",
          "https://raw.githubusercontent.com/Stefodan21/fedora-bootstrap-suite/main/securitybootstrap.sh"
        ],
        "commandToExecute": "bash bootstrap.sh"
      }
    SETTINGS
  }
}