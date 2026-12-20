use crate::api::RadicalRow;
use crate::detect::normalize_kana;

/// Static Kangxi radical table (214 radicals).
pub struct RadicalInfo {
    pub number: u8,
    pub radical_char: char,
    pub stroke_count: u8,
    pub name_ja: &'static str,
    pub name_en: &'static str,
}

impl RadicalInfo {
    pub fn to_row(&self) -> RadicalRow {
        RadicalRow {
            radical_id: self.number,
            radical_char: self.radical_char.to_string(),
            stroke_count: self.stroke_count,
            name_ja: self.name_ja.to_owned(),
            name_en: self.name_en.to_owned(),
        }
    }
}

pub const KANGXI_RADICALS: [RadicalInfo; 214] = [
    RadicalInfo { number: 1, radical_char: '⼀', stroke_count: 1, name_ja: "いち", name_en: "one" },
    RadicalInfo { number: 2, radical_char: '⼁', stroke_count: 1, name_ja: "たてぼう", name_en: "line" },
    RadicalInfo { number: 3, radical_char: '⼂', stroke_count: 1, name_ja: "てん", name_en: "dot" },
    RadicalInfo { number: 4, radical_char: '⼃', stroke_count: 1, name_ja: "の", name_en: "slash" },
    RadicalInfo { number: 5, radical_char: '⼄', stroke_count: 1, name_ja: "おつ", name_en: "second" },
    RadicalInfo { number: 6, radical_char: '⼅', stroke_count: 1, name_ja: "はねぼう", name_en: "hook" },
    RadicalInfo { number: 7, radical_char: '⼆', stroke_count: 2, name_ja: "に", name_en: "two" },
    RadicalInfo { number: 8, radical_char: '⼇', stroke_count: 2, name_ja: "なべぶた", name_en: "lid" },
    RadicalInfo { number: 9, radical_char: '⼈', stroke_count: 2, name_ja: "ひと・にんべん", name_en: "man" },
    RadicalInfo { number: 10, radical_char: '⼉', stroke_count: 2, name_ja: "ひとあし", name_en: "legs" },
    RadicalInfo { number: 11, radical_char: '⼊', stroke_count: 2, name_ja: "いる", name_en: "enter" },
    RadicalInfo { number: 12, radical_char: '⼋', stroke_count: 2, name_ja: "はち", name_en: "eight" },
    RadicalInfo { number: 13, radical_char: '⼌', stroke_count: 2, name_ja: "けいがまえ", name_en: "down box" },
    RadicalInfo { number: 14, radical_char: '⼍', stroke_count: 2, name_ja: "わかんむり", name_en: "cover" },
    RadicalInfo { number: 15, radical_char: '⼎', stroke_count: 2, name_ja: "にすい", name_en: "ice" },
    RadicalInfo { number: 16, radical_char: '⼏', stroke_count: 2, name_ja: "つくえ", name_en: "table" },
    RadicalInfo { number: 17, radical_char: '⼐', stroke_count: 2, name_ja: "うけばこ", name_en: "open box" },
    RadicalInfo { number: 18, radical_char: '⼑', stroke_count: 2, name_ja: "かたな・りっとう", name_en: "knife" },
    RadicalInfo { number: 19, radical_char: '⼒', stroke_count: 2, name_ja: "ちから", name_en: "power" },
    RadicalInfo { number: 20, radical_char: '⼓', stroke_count: 2, name_ja: "つつみがまえ", name_en: "wrap" },
    RadicalInfo { number: 21, radical_char: '⼔', stroke_count: 2, name_ja: "さじ", name_en: "spoon" },
    RadicalInfo { number: 22, radical_char: '⼕', stroke_count: 2, name_ja: "はこがまえ", name_en: "right open box" },
    RadicalInfo { number: 23, radical_char: '⼖', stroke_count: 2, name_ja: "かくしがまえ", name_en: "hiding enclosure" },
    RadicalInfo { number: 24, radical_char: '⼗', stroke_count: 2, name_ja: "じゅう", name_en: "ten" },
    RadicalInfo { number: 25, radical_char: '⼘', stroke_count: 2, name_ja: "ぼく", name_en: "divination" },
    RadicalInfo { number: 26, radical_char: '⼙', stroke_count: 2, name_ja: "ふしづくり", name_en: "seal" },
    RadicalInfo { number: 27, radical_char: '⼚', stroke_count: 2, name_ja: "がんだれ", name_en: "cliff" },
    RadicalInfo { number: 28, radical_char: '⼛', stroke_count: 2, name_ja: "む", name_en: "private" },
    RadicalInfo { number: 29, radical_char: '⼜', stroke_count: 2, name_ja: "また", name_en: "again" },
    RadicalInfo { number: 30, radical_char: '⼝', stroke_count: 3, name_ja: "くち・くちへん", name_en: "mouth" },
    RadicalInfo { number: 31, radical_char: '⼞', stroke_count: 3, name_ja: "くにがまえ", name_en: "enclosure" },
    RadicalInfo { number: 32, radical_char: '⼟', stroke_count: 3, name_ja: "つち・つちへん", name_en: "earth" },
    RadicalInfo { number: 33, radical_char: '⼠', stroke_count: 3, name_ja: "さむらい", name_en: "scholar" },
    RadicalInfo { number: 34, radical_char: '⼡', stroke_count: 3, name_ja: "ふゆがしら", name_en: "go" },
    RadicalInfo { number: 35, radical_char: '⼢', stroke_count: 3, name_ja: "すいにょう", name_en: "go slowly" },
    RadicalInfo { number: 36, radical_char: '⼣', stroke_count: 3, name_ja: "ゆうべ", name_en: "evening" },
    RadicalInfo { number: 37, radical_char: '⼤', stroke_count: 3, name_ja: "だい", name_en: "big" },
    RadicalInfo { number: 38, radical_char: '⼥', stroke_count: 3, name_ja: "おんな・おんなへん", name_en: "woman" },
    RadicalInfo { number: 39, radical_char: '⼦', stroke_count: 3, name_ja: "こ・こへん", name_en: "child" },
    RadicalInfo { number: 40, radical_char: '⼧', stroke_count: 3, name_ja: "うかんむり", name_en: "roof" },
    RadicalInfo { number: 41, radical_char: '⼨', stroke_count: 3, name_ja: "すん", name_en: "inch" },
    RadicalInfo { number: 42, radical_char: '⼩', stroke_count: 3, name_ja: "しょう", name_en: "small" },
    RadicalInfo { number: 43, radical_char: '⼪', stroke_count: 3, name_ja: "まげあし", name_en: "lame" },
    RadicalInfo { number: 44, radical_char: '⼫', stroke_count: 3, name_ja: "しかばね", name_en: "corpse" },
    RadicalInfo { number: 45, radical_char: '⼬', stroke_count: 3, name_ja: "てつ", name_en: "sprout" },
    RadicalInfo { number: 46, radical_char: '⼭', stroke_count: 3, name_ja: "やま・やまへん", name_en: "mountain" },
    RadicalInfo { number: 47, radical_char: '⼮', stroke_count: 3, name_ja: "かわ・まがりかわ", name_en: "river" },
    RadicalInfo { number: 48, radical_char: '⼯', stroke_count: 3, name_ja: "たくみ", name_en: "work" },
    RadicalInfo { number: 49, radical_char: '⼰', stroke_count: 3, name_ja: "おのれ", name_en: "oneself" },
    RadicalInfo { number: 50, radical_char: '⼱', stroke_count: 3, name_ja: "はば・はばへん", name_en: "turban" },
    RadicalInfo { number: 51, radical_char: '⼲', stroke_count: 3, name_ja: "ほす", name_en: "dry" },
    RadicalInfo { number: 52, radical_char: '⼳', stroke_count: 3, name_ja: "いとがしら", name_en: "short thread" },
    RadicalInfo { number: 53, radical_char: '⼴', stroke_count: 3, name_ja: "まだれ", name_en: "dotted cliff" },
    RadicalInfo { number: 54, radical_char: '⼵', stroke_count: 3, name_ja: "えんにょう", name_en: "long stride" },
    RadicalInfo { number: 55, radical_char: '⼶', stroke_count: 3, name_ja: "にじゅうあし", name_en: "two hands" },
    RadicalInfo { number: 56, radical_char: '⼷', stroke_count: 3, name_ja: "しきがまえ", name_en: "shoot" },
    RadicalInfo { number: 57, radical_char: '⼸', stroke_count: 3, name_ja: "ゆみ・ゆみへん", name_en: "bow" },
    RadicalInfo { number: 58, radical_char: '⼹', stroke_count: 3, name_ja: "けいがしら", name_en: "snout" },
    RadicalInfo { number: 59, radical_char: '⼺', stroke_count: 3, name_ja: "さんづくり", name_en: "bristle" },
    RadicalInfo { number: 60, radical_char: '⼻', stroke_count: 3, name_ja: "ぎょうにんべん", name_en: "step" },
    RadicalInfo { number: 61, radical_char: '⼼', stroke_count: 4, name_ja: "こころ・りっしんべん", name_en: "heart" },
    RadicalInfo { number: 62, radical_char: '⼽', stroke_count: 4, name_ja: "ほこづくり", name_en: "halberd" },
    RadicalInfo { number: 63, radical_char: '⼾', stroke_count: 4, name_ja: "とだれ", name_en: "door" },
    RadicalInfo { number: 64, radical_char: '⼿', stroke_count: 4, name_ja: "て・てへん", name_en: "hand" },
    RadicalInfo { number: 65, radical_char: '⽀', stroke_count: 4, name_ja: "しにょう", name_en: "branch" },
    RadicalInfo { number: 66, radical_char: '⽁', stroke_count: 4, name_ja: "のぶん・ぼくづくり", name_en: "rap" },
    RadicalInfo { number: 67, radical_char: '⽂', stroke_count: 4, name_ja: "ぶん", name_en: "script" },
    RadicalInfo { number: 68, radical_char: '⽃', stroke_count: 4, name_ja: "ます", name_en: "dipper" },
    RadicalInfo { number: 69, radical_char: '⽄', stroke_count: 4, name_ja: "おのづくり", name_en: "axe" },
    RadicalInfo { number: 70, radical_char: '⽅', stroke_count: 4, name_ja: "ほう・かたへん", name_en: "square" },
    RadicalInfo { number: 71, radical_char: '⽆', stroke_count: 4, name_ja: "なし", name_en: "not" },
    RadicalInfo { number: 72, radical_char: '⽇', stroke_count: 4, name_ja: "ひ・にちへん", name_en: "sun" },
    RadicalInfo { number: 73, radical_char: '⽈', stroke_count: 4, name_ja: "ひらび", name_en: "say" },
    RadicalInfo { number: 74, radical_char: '⽉', stroke_count: 4, name_ja: "つき・にくづき", name_en: "moon" },
    RadicalInfo { number: 75, radical_char: '⽊', stroke_count: 4, name_ja: "き・きへん", name_en: "tree" },
    RadicalInfo { number: 76, radical_char: '⽋', stroke_count: 4, name_ja: "あくび", name_en: "lack" },
    RadicalInfo { number: 77, radical_char: '⽌', stroke_count: 4, name_ja: "とめる", name_en: "stop" },
    RadicalInfo { number: 78, radical_char: '⽍', stroke_count: 4, name_ja: "がつへん", name_en: "death" },
    RadicalInfo { number: 79, radical_char: '⽎', stroke_count: 4, name_ja: "るまた", name_en: "weapon" },
    RadicalInfo { number: 80, radical_char: '⽏', stroke_count: 4, name_ja: "なかれ", name_en: "do not" },
    RadicalInfo { number: 81, radical_char: '⽐', stroke_count: 4, name_ja: "くらべる", name_en: "compare" },
    RadicalInfo { number: 82, radical_char: '⽑', stroke_count: 4, name_ja: "け", name_en: "fur" },
    RadicalInfo { number: 83, radical_char: '⽒', stroke_count: 4, name_ja: "うじ", name_en: "clan" },
    RadicalInfo { number: 84, radical_char: '⽓', stroke_count: 4, name_ja: "きがまえ", name_en: "steam" },
    RadicalInfo { number: 85, radical_char: '⽔', stroke_count: 4, name_ja: "みず・さんずい", name_en: "water" },
    RadicalInfo { number: 86, radical_char: '⽕', stroke_count: 4, name_ja: "ひ・ひへん・れっか", name_en: "fire" },
    RadicalInfo { number: 87, radical_char: '⽖', stroke_count: 4, name_ja: "つめ・つめかんむり", name_en: "claw" },
    RadicalInfo { number: 88, radical_char: '⽗', stroke_count: 4, name_ja: "ちち", name_en: "father" },
    RadicalInfo { number: 89, radical_char: '⽘', stroke_count: 4, name_ja: "こう", name_en: "double x" },
    RadicalInfo { number: 90, radical_char: '⽙', stroke_count: 4, name_ja: "しょうへん", name_en: "half tree trunk" },
    RadicalInfo { number: 91, radical_char: '⽚', stroke_count: 4, name_ja: "かたへん", name_en: "slice" },
    RadicalInfo { number: 92, radical_char: '⽛', stroke_count: 4, name_ja: "きば", name_en: "fang" },
    RadicalInfo { number: 93, radical_char: '⽜', stroke_count: 4, name_ja: "うし・うしへん", name_en: "cow" },
    RadicalInfo { number: 94, radical_char: '⽝', stroke_count: 4, name_ja: "いぬ・けものへん", name_en: "dog" },
    RadicalInfo { number: 95, radical_char: '⽞', stroke_count: 5, name_ja: "げん", name_en: "profound" },
    RadicalInfo { number: 96, radical_char: '⽟', stroke_count: 5, name_ja: "たま・たまへん・おうへん", name_en: "jade" },
    RadicalInfo { number: 97, radical_char: '⽠', stroke_count: 5, name_ja: "うり", name_en: "melon" },
    RadicalInfo { number: 98, radical_char: '⽡', stroke_count: 5, name_ja: "かわら", name_en: "tile" },
    RadicalInfo { number: 99, radical_char: '⽢', stroke_count: 5, name_ja: "あまい", name_en: "sweet" },
    RadicalInfo { number: 100, radical_char: '⽣', stroke_count: 5, name_ja: "うまれる", name_en: "life" },
    RadicalInfo { number: 101, radical_char: '⽤', stroke_count: 5, name_ja: "もちいる", name_en: "use" },
    RadicalInfo { number: 102, radical_char: '⽥', stroke_count: 5, name_ja: "た・たへん", name_en: "field" },
    RadicalInfo { number: 103, radical_char: '⽦', stroke_count: 5, name_ja: "ひき", name_en: "bolt of cloth" },
    RadicalInfo { number: 104, radical_char: '⽧', stroke_count: 5, name_ja: "やまいだれ", name_en: "sickness" },
    RadicalInfo { number: 105, radical_char: '⽨', stroke_count: 5, name_ja: "はつがしら", name_en: "footsteps" },
    RadicalInfo { number: 106, radical_char: '⽩', stroke_count: 5, name_ja: "しろ・しろへん", name_en: "white" },
    RadicalInfo { number: 107, radical_char: '⽪', stroke_count: 5, name_ja: "かわ", name_en: "skin" },
    RadicalInfo { number: 108, radical_char: '⽫', stroke_count: 5, name_ja: "さら", name_en: "dish" },
    RadicalInfo { number: 109, radical_char: '⽬', stroke_count: 5, name_ja: "め・めへん", name_en: "eye" },
    RadicalInfo { number: 110, radical_char: '⽭', stroke_count: 5, name_ja: "ほこ", name_en: "spear" },
    RadicalInfo { number: 111, radical_char: '⽮', stroke_count: 5, name_ja: "や・やへん", name_en: "arrow" },
    RadicalInfo { number: 112, radical_char: '⽯', stroke_count: 5, name_ja: "いし・いしへん", name_en: "stone" },
    RadicalInfo { number: 113, radical_char: '⽰', stroke_count: 5, name_ja: "しめす・しめすへん", name_en: "spirit" },
    RadicalInfo { number: 114, radical_char: '⽱', stroke_count: 5, name_ja: "ぐうのあし", name_en: "track" },
    RadicalInfo { number: 115, radical_char: '⽲', stroke_count: 5, name_ja: "のぎ・のぎへん", name_en: "grain" },
    RadicalInfo { number: 116, radical_char: '⽳', stroke_count: 5, name_ja: "あな・あなかんむり", name_en: "cave" },
    RadicalInfo { number: 117, radical_char: '⽴', stroke_count: 5, name_ja: "たつ・たつへん", name_en: "stand" },
    RadicalInfo { number: 118, radical_char: '⽵', stroke_count: 6, name_ja: "たけ・たけかんむり", name_en: "bamboo" },
    RadicalInfo { number: 119, radical_char: '⽶', stroke_count: 6, name_ja: "こめ・こめへん", name_en: "rice" },
    RadicalInfo { number: 120, radical_char: '⽷', stroke_count: 6, name_ja: "いと・いとへん", name_en: "silk" },
    RadicalInfo { number: 121, radical_char: '⽸', stroke_count: 6, name_ja: "ほとぎ", name_en: "jar" },
    RadicalInfo { number: 122, radical_char: '⽹', stroke_count: 6, name_ja: "あみがしら", name_en: "net" },
    RadicalInfo { number: 123, radical_char: '⽺', stroke_count: 6, name_ja: "ひつじ", name_en: "sheep" },
    RadicalInfo { number: 124, radical_char: '⽻', stroke_count: 6, name_ja: "はね", name_en: "feather" },
    RadicalInfo { number: 125, radical_char: '⽼', stroke_count: 6, name_ja: "おいかんむり", name_en: "old" },
    RadicalInfo { number: 126, radical_char: '⽽', stroke_count: 6, name_ja: "しこうして", name_en: "and" },
    RadicalInfo { number: 127, radical_char: '⽾', stroke_count: 6, name_ja: "すきへん", name_en: "plow" },
    RadicalInfo { number: 128, radical_char: '⽿', stroke_count: 6, name_ja: "みみ・みみへん", name_en: "ear" },
    RadicalInfo { number: 129, radical_char: '⾀', stroke_count: 6, name_ja: "ふでづくり", name_en: "brush" },
    RadicalInfo { number: 130, radical_char: '⾁', stroke_count: 6, name_ja: "にく・にくづき", name_en: "meat" },
    RadicalInfo { number: 131, radical_char: '⾂', stroke_count: 6, name_ja: "しん", name_en: "minister" },
    RadicalInfo { number: 132, radical_char: '⾃', stroke_count: 6, name_ja: "みずから", name_en: "self" },
    RadicalInfo { number: 133, radical_char: '⾄', stroke_count: 6, name_ja: "いたる", name_en: "arrive" },
    RadicalInfo { number: 134, radical_char: '⾅', stroke_count: 6, name_ja: "うす", name_en: "mortar" },
    RadicalInfo { number: 135, radical_char: '⾆', stroke_count: 6, name_ja: "した", name_en: "tongue" },
    RadicalInfo { number: 136, radical_char: '⾇', stroke_count: 6, name_ja: "まいあし", name_en: "oppose" },
    RadicalInfo { number: 137, radical_char: '⾈', stroke_count: 6, name_ja: "ふね・ふねへん", name_en: "boat" },
    RadicalInfo { number: 138, radical_char: '⾉', stroke_count: 6, name_ja: "うしとら", name_en: "stopping" },
    RadicalInfo { number: 139, radical_char: '⾊', stroke_count: 6, name_ja: "いろ", name_en: "color" },
    RadicalInfo { number: 140, radical_char: '⾋', stroke_count: 6, name_ja: "くさ・くさかんむり", name_en: "grass" },
    RadicalInfo { number: 141, radical_char: '⾌', stroke_count: 6, name_ja: "とらがしら", name_en: "tiger" },
    RadicalInfo { number: 142, radical_char: '⾍', stroke_count: 6, name_ja: "むし・むしへん", name_en: "insect" },
    RadicalInfo { number: 143, radical_char: '⾎', stroke_count: 6, name_ja: "ち", name_en: "blood" },
    RadicalInfo { number: 144, radical_char: '⾏', stroke_count: 6, name_ja: "ぎょうがまえ", name_en: "walk enclosure" },
    RadicalInfo { number: 145, radical_char: '⾐', stroke_count: 6, name_ja: "ころも・ころもへん", name_en: "clothes" },
    RadicalInfo { number: 146, radical_char: '⾑', stroke_count: 6, name_ja: "にし・おおい", name_en: "west" },
    RadicalInfo { number: 147, radical_char: '⾒', stroke_count: 7, name_ja: "みる", name_en: "see" },
    RadicalInfo { number: 148, radical_char: '⾓', stroke_count: 7, name_ja: "つの・つのへん", name_en: "horn" },
    RadicalInfo { number: 149, radical_char: '⾔', stroke_count: 7, name_ja: "ことば・ごんべん", name_en: "speech" },
    RadicalInfo { number: 150, radical_char: '⾕', stroke_count: 7, name_ja: "たに", name_en: "valley" },
    RadicalInfo { number: 151, radical_char: '⾖', stroke_count: 7, name_ja: "まめ", name_en: "bean" },
    RadicalInfo { number: 152, radical_char: '⾗', stroke_count: 7, name_ja: "いのこ", name_en: "pig" },
    RadicalInfo { number: 153, radical_char: '⾘', stroke_count: 7, name_ja: "むじなへん", name_en: "badger" },
    RadicalInfo { number: 154, radical_char: '⾙', stroke_count: 7, name_ja: "かい・かいへん", name_en: "shell" },
    RadicalInfo { number: 155, radical_char: '⾚', stroke_count: 7, name_ja: "あか", name_en: "red" },
    RadicalInfo { number: 156, radical_char: '⾛', stroke_count: 7, name_ja: "はしる・そうにょう", name_en: "run" },
    RadicalInfo { number: 157, radical_char: '⾜', stroke_count: 7, name_ja: "あし・あしへん", name_en: "foot" },
    RadicalInfo { number: 158, radical_char: '⾝', stroke_count: 7, name_ja: "み・みへん", name_en: "body" },
    RadicalInfo { number: 159, radical_char: '⾞', stroke_count: 7, name_ja: "くるま・くるまへん", name_en: "cart" },
    RadicalInfo { number: 160, radical_char: '⾟', stroke_count: 7, name_ja: "からい", name_en: "bitter" },
    RadicalInfo { number: 161, radical_char: '⾠', stroke_count: 7, name_ja: "しんのたつ", name_en: "morning" },
    RadicalInfo { number: 162, radical_char: '⾡', stroke_count: 7, name_ja: "しんにょう", name_en: "walk" },
    RadicalInfo { number: 163, radical_char: '⾢', stroke_count: 7, name_ja: "おおざと", name_en: "city" },
    RadicalInfo { number: 164, radical_char: '⾣', stroke_count: 7, name_ja: "とり・とりへん", name_en: "wine" },
    RadicalInfo { number: 165, radical_char: '⾤', stroke_count: 7, name_ja: "のごめ", name_en: "distinguish" },
    RadicalInfo { number: 166, radical_char: '⾥', stroke_count: 7, name_ja: "さと・さとへん", name_en: "village" },
    RadicalInfo { number: 167, radical_char: '⾦', stroke_count: 8, name_ja: "かね・かねへん", name_en: "gold" },
    RadicalInfo { number: 168, radical_char: '⾧', stroke_count: 8, name_ja: "ながい", name_en: "long" },
    RadicalInfo { number: 169, radical_char: '⾨', stroke_count: 8, name_ja: "もん・もんがまえ", name_en: "gate" },
    RadicalInfo { number: 170, radical_char: '⾩', stroke_count: 8, name_ja: "こざとへん", name_en: "mound" },
    RadicalInfo { number: 171, radical_char: '⾪', stroke_count: 8, name_ja: "れいづくり", name_en: "slave" },
    RadicalInfo { number: 172, radical_char: '⾫', stroke_count: 8, name_ja: "ふるとり", name_en: "short tailed bird" },
    RadicalInfo { number: 173, radical_char: '⾬', stroke_count: 8, name_ja: "あめ・あめかんむり", name_en: "rain" },
    RadicalInfo { number: 174, radical_char: '⾭', stroke_count: 8, name_ja: "あお", name_en: "blue" },
    RadicalInfo { number: 175, radical_char: '⾮', stroke_count: 8, name_ja: "あらず", name_en: "wrong" },
    RadicalInfo { number: 176, radical_char: '⾯', stroke_count: 9, name_ja: "めん", name_en: "face" },
    RadicalInfo { number: 177, radical_char: '⾰', stroke_count: 9, name_ja: "かわへん", name_en: "leather" },
    RadicalInfo { number: 178, radical_char: '⾱', stroke_count: 9, name_ja: "なめしがわ", name_en: "tanned leather" },
    RadicalInfo { number: 179, radical_char: '⾲', stroke_count: 9, name_ja: "にら", name_en: "leek" },
    RadicalInfo { number: 180, radical_char: '⾳', stroke_count: 9, name_ja: "おと", name_en: "sound" },
    RadicalInfo { number: 181, radical_char: '⾴', stroke_count: 9, name_ja: "おおがい", name_en: "leaf" },
    RadicalInfo { number: 182, radical_char: '⾵', stroke_count: 9, name_ja: "かぜ", name_en: "wind" },
    RadicalInfo { number: 183, radical_char: '⾶', stroke_count: 9, name_ja: "とぶ", name_en: "fly" },
    RadicalInfo { number: 184, radical_char: '⾷', stroke_count: 9, name_ja: "しょく・しょくへん", name_en: "eat" },
    RadicalInfo { number: 185, radical_char: '⾸', stroke_count: 9, name_ja: "くび", name_en: "head" },
    RadicalInfo { number: 186, radical_char: '⾹', stroke_count: 9, name_ja: "かおり", name_en: "fragrant" },
    RadicalInfo { number: 187, radical_char: '⾺', stroke_count: 10, name_ja: "うま・うまへん", name_en: "horse" },
    RadicalInfo { number: 188, radical_char: '⾻', stroke_count: 10, name_ja: "ほね・ほねへん", name_en: "bone" },
    RadicalInfo { number: 189, radical_char: '⾼', stroke_count: 10, name_ja: "たかい", name_en: "tall" },
    RadicalInfo { number: 190, radical_char: '⾽', stroke_count: 10, name_ja: "かみがしら", name_en: "hair" },
    RadicalInfo { number: 191, radical_char: '⾾', stroke_count: 10, name_ja: "とうがまえ", name_en: "fight" },
    RadicalInfo { number: 192, radical_char: '⾿', stroke_count: 10, name_ja: "においざけ", name_en: "sacrificial wine" },
    RadicalInfo { number: 193, radical_char: '⿀', stroke_count: 10, name_ja: "かなえ", name_en: "cauldron" },
    RadicalInfo { number: 194, radical_char: '⿁', stroke_count: 10, name_ja: "おに", name_en: "ghost" },
    RadicalInfo { number: 195, radical_char: '⿂', stroke_count: 11, name_ja: "うお・うおへん", name_en: "fish" },
    RadicalInfo { number: 196, radical_char: '⿃', stroke_count: 11, name_ja: "とり", name_en: "bird" },
    RadicalInfo { number: 197, radical_char: '⿄', stroke_count: 11, name_ja: "しお", name_en: "salt" },
    RadicalInfo { number: 198, radical_char: '⿅', stroke_count: 11, name_ja: "しか", name_en: "deer" },
    RadicalInfo { number: 199, radical_char: '⿆', stroke_count: 11, name_ja: "むぎ", name_en: "wheat" },
    RadicalInfo { number: 200, radical_char: '⿇', stroke_count: 11, name_ja: "あさ", name_en: "hemp" },
    RadicalInfo { number: 201, radical_char: '⿈', stroke_count: 12, name_ja: "き", name_en: "yellow" },
    RadicalInfo { number: 202, radical_char: '⿉', stroke_count: 12, name_ja: "きび", name_en: "millet" },
    RadicalInfo { number: 203, radical_char: '⿊', stroke_count: 12, name_ja: "くろ", name_en: "black" },
    RadicalInfo { number: 204, radical_char: '⿋', stroke_count: 12, name_ja: "ふつ", name_en: "embroidery" },
    RadicalInfo { number: 205, radical_char: '⿌', stroke_count: 13, name_ja: "かえる", name_en: "frog" },
    RadicalInfo { number: 206, radical_char: '⿍', stroke_count: 13, name_ja: "かなえ", name_en: "tripod" },
    RadicalInfo { number: 207, radical_char: '⿎', stroke_count: 13, name_ja: "つづみ", name_en: "drum" },
    RadicalInfo { number: 208, radical_char: '⿏', stroke_count: 13, name_ja: "ねずみ", name_en: "rat" },
    RadicalInfo { number: 209, radical_char: '⿐', stroke_count: 14, name_ja: "はな", name_en: "nose" },
    RadicalInfo { number: 210, radical_char: '⿑', stroke_count: 14, name_ja: "せい", name_en: "even" },
    RadicalInfo { number: 211, radical_char: '⿒', stroke_count: 15, name_ja: "は", name_en: "tooth" },
    RadicalInfo { number: 212, radical_char: '⿓', stroke_count: 16, name_ja: "りゅう", name_en: "dragon" },
    RadicalInfo { number: 213, radical_char: '⿔', stroke_count: 16, name_ja: "かめ", name_en: "turtle" },
    RadicalInfo { number: 214, radical_char: '⿕', stroke_count: 17, name_ja: "やく", name_en: "flute" },
];

pub fn find_radical(number: u8) -> Option<&'static RadicalInfo> {
    if !(1..=214).contains(&number) {
        return None;
    }
    Some(&KANGXI_RADICALS[(number - 1) as usize])
}

pub fn search_radicals(query: &str) -> Vec<&'static RadicalInfo> {
    let trimmed = query.trim();
    if trimmed.is_empty() {
        return Vec::new();
    }
    let norm_ja = normalize_kana(trimmed);
    let lower_en = trimmed.to_ascii_lowercase();
    KANGXI_RADICALS
        .iter()
        .filter(|r| {
            r.name_ja.contains(&norm_ja)
                || r.name_en.contains(&lower_en)
                || r.radical_char.to_string() == trimmed
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn has_all_214_radicals_in_order() {
        for (idx, rad) in KANGXI_RADICALS.iter().enumerate() {
            assert_eq!(rad.number as usize, idx + 1);
            assert!(rad.stroke_count >= 1);
            assert!(!rad.name_ja.is_empty());
            assert!(!rad.name_en.is_empty());
        }
    }

    #[test]
    fn searches_radicals_by_ja_and_en() {
        let ja = search_radicals("さんずい");
        assert_eq!(ja.iter().map(|r| r.number).collect::<Vec<_>>(), vec![85]);
        let en = search_radicals("water");
        assert_eq!(en.iter().map(|r| r.number).collect::<Vec<_>>(), vec![85]);
        let kata = search_radicals("ニンベン");
        assert_eq!(kata.iter().map(|r| r.number).collect::<Vec<_>>(), vec![9, 60]);
    }
}
