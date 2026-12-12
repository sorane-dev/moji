// Map each GJS member to its cluster while preserving the source member order.
export function parseClusters(csv) {
  const lines = csv.trim().split(/\r?\n/);
  if (lines.shift() !== "member_codepoint,cluster_id,representative_codepoint") {
    throw new Error("Unexpected GJS cluster CSV header");
  }
  const clusters = new Map();
  const byCharacter = new Map();
  for (const line of lines) {
    const [encoded, id] = line.split(",");
    const code = Number(encoded);
    if (!/^0x[\da-f]+$/i.test(encoded) || !id || code > 0x10ffff ||
        (code >= 0xd800 && code <= 0xdfff)) {
      throw new Error("Invalid GJS cluster row");
    }
    const character = String.fromCodePoint(code);
    if (byCharacter.has(character)) throw new Error("Duplicate GJS cluster member");
    let group = clusters.get(id);
    if (!group) {
      group = [];
      clusters.set(id, group);
    }
    group.push(character);
    byCharacter.set(character, group);
  }
  return byCharacter;
}

export function relatedMatches(byCharacter, matches) {
  const seen = new Set();
  const candidates = new Set(matches);
  const related = [];
  for (const match of matches) {
    const cluster = byCharacter.get(match);
    if (!cluster || seen.has(cluster)) continue;
    seen.add(cluster);
    const variants = cluster.filter(character => !candidates.has(character));
    if (variants.length) {
      related.push({ matches: matches.filter(character => byCharacter.get(character) === cluster), variants });
    }
  }
  return related;
}
