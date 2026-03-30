<i18n lang="yaml">
en:
  brain_expected:
    length_label: "Expected length:"
    prefix_label: "Expected prefix:"
    uuid_label: "Expected format:"
    email: "Expected to be an email address"
    characters_label: "Expected characters:"
    identical_label: "Should be the same as"
  brain_chars:
    numeric: "numeric"
    lowercase: "lowercase letters only"
    uppercase: "uppercase letters only"
    lowercase_numeric: "lowercase letters + numbers"
    uppercase_numeric: "uppercase letters + numbers"
    hex_lower: "lowercase hex (a-f, 0-9)"
    hex_upper: "uppercase hex (A-F, 0-9)"
    hex: "hex (0-9, a-f, A-F)"

cs:
  brain_expected:
    length_label: "Očekávaná délka:"
    prefix_label: "Očekávaný prefix:"
    uuid_label: "Očekávaný formát:"
    email: "Očekávaná e-mailová adresa"
    characters_label: "Očekávané znaky:"
    identical_label: "Mělo by být stejné jako"
  brain_chars:
    numeric: "pouze číslice"
    lowercase: "pouze malá písmena"
    uppercase: "pouze velká písmena"
    lowercase_numeric: "malá písmena + číslice"
    uppercase_numeric: "velká písmena + číslice"
    hex_lower: "hex (a-f, 0-9)"
    hex_upper: "hex (A-F, 0-9)"
    hex: "hex (0-9, a-f, A-F)"
</i18n>

<template>
  <div v-if="hints.length" class="text-caption text-medium-emphasis">
    <div v-for="(hint, i) in hints" :key="i">
      <span class="me-1 hint-icon">
        <span v-if="hint.satisfied === null" class="hint-bullet">•</span>
        <v-icon
          v-else
          size="x-small"
          :color="hint.satisfied === true ? 'success' : 'grey'"
        >
          {{ hint.satisfied === true ? "fa fa-check" : "fa fa-times" }}
        </v-icon>
      </span>
      <span
        v-for="(p, pi) in hint.parts"
        :key="pi"
        :class="[
          p.bold ? 'font-weight-bold' : '',
          hint.satisfied === true ? 'text-success' : 'text-medium-emphasis',
        ]"
        >{{ p.text }}</span
      >
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";

defineOptions({ name: "SushiBrainFieldHints" });
const { t } = useI18n();

type CharacterKind =
  | "numeric"
  | "lowercase"
  | "uppercase"
  | "lowercase_numeric"
  | "uppercase_numeric"
  | "hex_lower"
  | "hex_upper"
  | "hex"
  | "mixed";

interface BrainFieldValues {
  /* current values from the form that user is filling*/
  requestor_id?: string;
  customer_id?: string;
  api_key?: string;
}

type BrainFieldKey = keyof BrainFieldValues;

interface BrainValidator {
  length: number | null;
  common_prefix: string;
  is_uuid: boolean;
  is_email: boolean;
  mandatory: boolean;
  characters: CharacterKind;
  identical?: BrainFieldKey[];
}

interface HintPart {
  text: string;
  bold?: boolean;
}

interface Hint {
  parts: HintPart[] /* rich text */;
  satisfied:
    | boolean
    | null /* null = not written yet, true = satisfied, false = not satisfied*/;
}

const props = defineProps<{
  validator: BrainValidator | null;
  value: string;
  allValues: BrainFieldValues;
}>();

type CharacterClassKind = Exclude<CharacterKind, "mixed">;

const CHARACTER_CLASS_MAP: Record<CharacterClassKind, string> = {
  hex_lower: "0-9a-f",
  hex_upper: "0-9A-F",
  hex: "0-9a-fA-F",
  numeric: "0-9",
  lowercase: "a-z",
  uppercase: "A-Z",
  lowercase_numeric: "a-z0-9",
  uppercase_numeric: "A-Z0-9",
};

function charactersSatisfied(
  characters: CharacterClassKind,
  val: string,
): boolean | null {
  if (!val) return null;
  const cls = CHARACTER_CLASS_MAP[characters];
  return new RegExp(`^[${cls}]+$`).test(val);
}

function formatFieldLabel(fieldKey: BrainFieldKey): string {
  const labels: Record<BrainFieldKey, string> = {
    api_key: "API key",
    customer_id: "Customer ID",
    requestor_id: "Requestor ID",
  };
  return labels[fieldKey];
}

const hints = computed<Hint[]>(() => {
  const validator = props.validator;
  if (!validator) return [];

  const val = props.value || "";
  const result: Hint[] = [];

  if (validator.length) {
    result.push({
      parts: [
        { text: t("brain_expected.length_label") + " " },
        { text: String(validator.length), bold: true },
      ],
      satisfied: val.length === 0 ? null : val.length === validator.length,
    });
  }

  if (validator.common_prefix) {
    result.push({
      parts: [
        { text: t("brain_expected.prefix_label") + " " },
        { text: String(validator.common_prefix), bold: true },
      ],
      satisfied:
        val.length === 0 ? null : val.startsWith(validator.common_prefix),
    });
  }

  if (validator.is_uuid) {
    const uuidMask = "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx";
    const uuidRe =
      /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
    result.push({
      parts: [
        { text: t("brain_expected.uuid_label") + " " },
        { text: uuidMask, bold: true },
      ],
      satisfied: val.length === 0 ? null : uuidRe.test(val),
    });
  }

  if (validator.is_email) {
    const emailRe = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;
    result.push({
      parts: [{ text: t("brain_expected.email") }],
      satisfied: val.length === 0 ? null : emailRe.test(val),
    });
  }

  if (validator.characters && validator.characters !== "mixed") {
    const label = t("brain_expected.characters_label") + " ";
    const desc = t(`brain_chars.${validator.characters}`);
    result.push({
      parts: [{ text: label }, { text: desc, bold: true }],
      satisfied: charactersSatisfied(validator.characters, val),
    });
  }

  if (validator.identical?.length) {
    const targets = validator.identical.map(formatFieldLabel).join(", ");
    const satisfied =
      val.length === 0
        ? null
        : validator.identical.every(
            (targetKey) => (props.allValues?.[targetKey] || "") === val,
          );
    result.push({
      parts: [
        { text: t("brain_expected.identical_label") + " " },
        { text: `${targets}.`, bold: true },
      ],
      satisfied,
    });
  }

  return result;
});
</script>

<style scoped>
.hint-icon {
  display: inline-flex;
  width: 14px;
  align-items: center;
  justify-content: center;
}
.hint-bullet {
  line-height: 1;
}
</style>
