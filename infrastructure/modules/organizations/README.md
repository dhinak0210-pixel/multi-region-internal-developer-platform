# AWS Organizations Module (`infrastructure/modules/organizations`)

Safely integrates with an existing AWS Organization (`create_organization = false`, default) or creates a new AWS Organization with `ALL` features and security service principals enabled when run from a clean management account (`create_organization = true`).

## Example

```hcl
module "organizations" {
  source              = "../../modules/organizations"
  create_organization = false
}
```
