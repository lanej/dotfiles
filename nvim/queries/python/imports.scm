(import_statement name: (dotted_name . (identifier) @module))
(import_statement name: (aliased_import alias: (identifier) @module.alias))
(import_from_statement name: (dotted_name (identifier) @name)) @statement
(import_from_statement name: (aliased_import
  name: (dotted_name (identifier) @name)
  alias: (identifier) @alias)) @statement
