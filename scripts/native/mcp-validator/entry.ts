import { AjvJsonSchemaValidator } from '@sdk/validator'
const provider = new AjvJsonSchemaValidator()

// Independent MCP tools and later revisions can reuse the same $id. Keep
// their definitions separate from each other and from the SDK output registry.
const inputs = new Map<string, ReturnType<AjvJsonSchemaValidator['getValidator']>>()
const inputCacheLimit = 16

function inputValidator(schema: Record<string, unknown>) {
  const key = JSON.stringify(schema)
  const validator = inputs.get(key) ?? new AjvJsonSchemaValidator().getValidator(schema)
  inputs.delete(key)
  inputs.set(key, validator)
  if (inputs.size > inputCacheLimit) inputs.delete(inputs.keys().next().value!)
  return validator
}

export function observe(operation: any) {
  let validator
  try {
    validator = operation.kind === 'input'
      ? inputValidator(operation.schema)
      : provider.getValidator(operation.schema)
  }
  catch (error) { return { compiled: false, message: error instanceof Error ? error.message : String(error) } }
  if (operation.compileOnly) return { compiled: true }
  const result = validator(operation.value)
  if (operation.kind === 'input') return { compiled: true, valid: result.valid, errorMessage: result.errorMessage }
  return { compiled: true, ...result }
}
