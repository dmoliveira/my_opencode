export const SECRET_REDACTION_DEFAULTS = {
  redactionToken: "[REDACTED_SECRET]",
  patterns: [
    "\\bsk-[A-Za-z0-9_\\-]{20,}",
    "ghp_[A-Za-z0-9]{20,}",
    "github_pat_[A-Za-z0-9_]{20,}",
    "AIza[0-9A-Za-z\\-_]{20,}",
    "(?s)-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----.*?-----END (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----",
    "(?i)(api[_-]?key|token|secret|password)\\s*[:=]\\s*['\"]?[A-Za-z0-9_\\-]{12,}",
  ],
  maxDepth: 12,
  maxNodes: 20000,
  maxChars: 2097152,
  providerMaxMessages: 20000,
  providerMaxNodes: 1000000,
  providerMaxChars: 134217728,
  providerMaxMessageChars: 33554432,
}
