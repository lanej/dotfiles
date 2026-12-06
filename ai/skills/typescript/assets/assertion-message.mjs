// Interpret a bounded expression grammar over hypothetical Boolean observations.
// Unsupported expressions have no prediction. No code from the inspected file is run.
function plain(ts, node) {
  while (ts.isParenthesizedExpression(node) || ts.isAssertionExpression(node) ||
         ts.isNonNullExpression(node) || ts.isSatisfiesExpression(node)) node = node.expression;
  return node;
}

const maxMessageLength = 8192;

function interpret(ts, expression, observe, text) {
  let remaining = 128;
  function value(node) {
    if (--remaining < 0) return;
    node = plain(ts, node);
    if (ts.isIdentifier(node)) return observe(node);
    if (node.kind === ts.SyntaxKind.TrueKeyword) return true;
    if (node.kind === ts.SyntaxKind.FalseKeyword) return false;
    if (ts.isPrefixUnaryExpression(node) && node.operator === ts.SyntaxKind.ExclamationToken) {
      const operand = value(node.operand);
      if (typeof operand === 'boolean') return !operand;
    }
    if (ts.isBinaryExpression(node)) {
      const op = node.operatorToken.kind;
      if (op !== ts.SyntaxKind.AmpersandAmpersandToken && op !== ts.SyntaxKind.BarBarToken) return;
      // Visit both operands so discovery sees the full condition even if one short-circuits.
      const left = value(node.left);
      const right = value(node.right);
      if (typeof left === 'boolean' && typeof right === 'boolean') {
        return op === ts.SyntaxKind.AmpersandAmpersandToken ? left && right : left || right;
      }
    }
    if (!text) return;
    if (ts.isStringLiteralLike(node)) return node.text;
    if (ts.isConditionalExpression(node)) {
      const test = value(node.condition);
      if (typeof test === 'boolean') return value(test ? node.whenTrue : node.whenFalse);
    }
    if (ts.isTemplateExpression(node)) {
      let result = node.head.text;
      for (const span of node.templateSpans) {
        const part = value(span.expression);
        if (part === undefined) return;
        if (result.length + String(part).length + span.literal.text.length > maxMessageLength) return;
        result += String(part) + span.literal.text;
      }
      return result;
    }
    if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression) &&
        node.expression.name.text === 'join' && node.arguments.length === 1) {
      const array = plain(ts, node.expression.expression);
      const separator = plain(ts, node.arguments[0]);
      if (!ts.isArrayLiteralExpression(array) || !ts.isStringLiteralLike(separator)) return;
      const parts = [];
      let length = 0;
      for (const element of array.elements) {
        const part = value(element);
        if (typeof part !== 'string') return;
        length += part.length + (parts.length ? separator.text.length : 0);
        if (length > maxMessageLength) return;
        parts.push(part);
      }
      return parts.join(separator.text);
    }
  }
  return value(expression);
}

export function predictMessage(ts, checker, message, predicate, resolveConst) {
  if (!message) return { kind: 'generated' };
  const format = resolveConst(ts, checker, message);
  if (ts.isStringLiteralLike(format)) return { kind: 'fixed', text: format.text };
  if (ts.isIdentifier(format) && format.text === 'undefined' &&
      !checker.getSymbolAtLocation(format)?.declarations?.length) return { kind: 'generated' };
  const unknown = { kind: 'unknown' };
  // A saved message may have captured a mutable parameter before the assertion.
  const savedFormat = ts.isIdentifier(plain(ts, message));
  const names = new Map();
  function discover(node) {
    const symbol = checker.getSymbolAtLocation(node);
    const decl = symbol?.valueDeclaration;
    if (!decl || symbol.declarations?.length !== 1) return;
    const constant = ts.isVariableDeclaration(decl) && (decl.parent.flags & ts.NodeFlags.Const);
    if (!constant && (savedFormat || !ts.isParameter(decl))) return;
    const possibleBoolean = ts.TypeFlags.BooleanLike | ts.TypeFlags.Unknown | ts.TypeFlags.Any;
    if (!(checker.getTypeAtLocation(node).flags & possibleBoolean)) return;
    if (!names.has(symbol)) names.set(symbol, node.text);
    if (names.size <= 3) return false;
  }
  const condition = interpret(ts, predicate, discover, false);
  if (typeof condition !== 'boolean' || !names.size || names.size > 3) return unknown;

  const symbols = [...names.keys()];
  const rows = [];
  for (let mask = 0; mask < 2 ** symbols.length; mask++) {
    const values = symbols.map((_, i) => Boolean(mask & (1 << i)));
    const lookup = node => values[symbols.indexOf(checker.getSymbolAtLocation(node))];
    if (interpret(ts, predicate, lookup, false)) continue;
    const rendered = interpret(ts, format, lookup, true);
    if (typeof rendered !== 'string' || rendered.length > maxMessageLength) return unknown;
    rows.push({ values, text: rendered });
  }
  return rows.length ? { kind: 'examples', labels: [...names.values()], rows } : unknown;
}
