import { readFileSync } from 'node:fs';
import { predictMessage } from './assertion-message.mjs';

const assertModule = /^(?:node:)?assert(?:\/strict)?$/;

function unwrap(ts, expression) {
  while (
    ts.isParenthesizedExpression(expression) || ts.isAsExpression(expression) ||
    ts.isTypeAssertionExpression(expression) || ts.isNonNullExpression(expression) ||
    ts.isSatisfiesExpression(expression)
  ) expression = expression.expression;
  return expression;
}

function declarationOf(checker, identifier) {
  const declarations = checker.getSymbolAtLocation(identifier)?.declarations;
  return declarations?.length === 1 ? declarations[0] : undefined;
}

function constInitializer(ts, declaration) {
  if (declaration && ts.isVariableDeclaration(declaration) &&
      ts.isVariableDeclarationList(declaration.parent) && (declaration.parent.flags & ts.NodeFlags.Const)) {
    return declaration.initializer;
  }
}

// Only the callable Boolean assertion APIs use this rule. Equality/diff matchers keep both operands.
function assertionMember(name) {
  if (name === 'ok') return 'ok';
  if (name === 'strict') return 'assert';
}

function assertionBinding(ts, checker, expression) {
  const node = unwrap(ts, expression);
  if (ts.isPropertyAccessExpression(node)) {
    const object = assertionBinding(ts, checker, node.expression);
    if (object === 'namespace' && node.name.text === 'default') return 'assert';
    if (object === 'assert' || object === 'namespace') return assertionMember(node.name.text);
    return;
  }
  if (ts.isCallExpression(node) && ts.isIdentifier(node.expression) && node.expression.text === 'require' &&
      !checker.getSymbolAtLocation(node.expression)?.declarations?.length && node.arguments.length === 1 &&
      ts.isStringLiteralLike(node.arguments[0]) && assertModule.test(node.arguments[0].text)) return 'assert';
  if (!ts.isIdentifier(node)) return;
  const decl = declarationOf(checker, node);
  if (!decl) return;

  let clause;
  let binding;
  if (ts.isImportClause(decl)) {
    clause = decl;
    binding = 'assert';
  } else if (ts.isNamespaceImport(decl)) {
    clause = decl.parent;
    binding = 'namespace';
  } else if (ts.isImportSpecifier(decl) && !decl.isTypeOnly) {
    clause = decl.parent.parent;
    const name = (decl.propertyName ?? decl.name).text;
    binding = name === 'default' ? 'assert' : assertionMember(name);
  }
  if (clause && !clause.isTypeOnly && ts.isStringLiteral(clause.parent.moduleSpecifier) &&
      assertModule.test(clause.parent.moduleSpecifier.text)) return binding;

  const destructured = ts.isBindingElement(decl) && ts.isObjectBindingPattern(decl.parent);
  const initializer = constInitializer(ts, destructured ? decl.parent.parent : decl);
  if (!initializer) return;
  // Check a direct require (optionally with .ok/.strict), avoiding mutable bindings and alias cycles.
  const value = unwrap(ts, initializer);
  const source = ts.isPropertyAccessExpression(value) ? value.expression : value;
  if (!ts.isCallExpression(source)) return;
  const required = assertionBinding(ts, checker, value);
  if (!destructured) return required;
  if (required === 'assert' && !decl.initializer && !decl.dotDotDotToken) {
    return assertionMember((decl.propertyName ?? decl.name).text);
  }
}

function resolveConst(ts, checker, expression, seen = new Set()) {
  let node = unwrap(ts, expression);
  while (ts.isIdentifier(node)) {
    const decl = declarationOf(checker, node);
    const value = constInitializer(ts, decl);
    if (!value || seen.has(decl)) break;
    seen.add(decl);
    node = unwrap(ts, value);
  }
  return node;
}

function booleanCondition(ts, checker, call) {
  const [condition] = call.arguments;
  if (!condition || call.arguments.length > 2 || ts.isSpreadElement(condition)) return;
  const binding = assertionBinding(ts, checker, call.expression);
  if (binding !== 'assert' && binding !== 'ok') return;

  const seen = new Set();
  const display = resolveConst(ts, checker, condition, seen);
  let predicate = display;
  while (ts.isPrefixUnaryExpression(predicate) && predicate.operator === ts.SyntaxKind.ExclamationToken) {
    predicate = resolveConst(ts, checker, predicate.operand, seen);
  }
  if (ts.isBinaryExpression(predicate) &&
      ['&&', '||', '===', '!==', '==', '!=', '>', '>=', '<', '<=', 'in', 'instanceof'].includes(predicate.operatorToken.getText())) {
    return display;
  }
}

// The compiler binds local names without loading a project's tsconfig, importing modules or running tests.
export function auditAssertions(ts, files, explain = false) {
  const options = { allowJs: true, noLib: true, noResolve: true, types: [], moduleDetection: ts.ModuleDetectionKind.Force };
  const host = ts.createCompilerHost(options, true);
  host.getSourceFile = (file, version) => ts.createSourceFile(file, readFileSync(file, 'utf8'), version, true);
  const program = ts.createProgram(files, options, host);
  const checker = program.getTypeChecker();
  const findings = [];
  for (const file of files) {
    const source = program.getSourceFile(file);
    if (!source) throw new Error('Could not read assertion audit input: ' + file);
    const [error] = program.getSyntacticDiagnostics(source);
    if (error) {
      const { line, character } = source.getLineAndCharacterOfPosition(error.start ?? 0);
      throw new Error(file + ':' + (line + 1) + ':' + (character + 1) + ': ' + ts.flattenDiagnosticMessageText(error.messageText, '\n'));
    }
    function visit(node) {
      if (ts.isCallExpression(node)) {
        const predicate = booleanCondition(ts, checker, node);
        if (predicate) {
          const message = predictMessage(ts, checker, node.arguments[1], node.arguments[0], resolveConst);
          const candidate = message.kind === 'fixed' || message.kind === 'generated' ||
            (message.kind === 'examples' && new Set(message.rows.map((row) => row.text)).size < message.rows.length);
          if (candidate || explain) {
            const { line, character } = source.getLineAndCharacterOfPosition(node.getStart(source));
            findings.push({
              file, line: line + 1, column: character + 1,
              condition: predicate.getText().replace(/\s+/g, ' ').trim(), message, candidate,
            });
          }
        }
      }
      ts.forEachChild(node, visit);
    }
    visit(source);
  }
  return findings;
}
