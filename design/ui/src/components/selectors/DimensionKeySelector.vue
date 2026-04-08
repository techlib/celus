<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<i18n lang="yaml">
en:
  possible_values: no possible value | {count} possible value | {count} possible values
  possible_values_truncated: There are too many possible values ({total}) to display all at once. Please use search to find relevant entries.

cs:
  possible_values: "{count} možná hodnota | {count} možné hodnoty | {count} možných hodnot"
  possible_values_truncated: Je k dispozici příliš mnoho hodnot ({total}), aby bylo možné je zobrazit najednou. Použijte vyhledávání k nalezení relevantních hodnot.
</i18n>

<template>
  <div class="full-width">
    <v-autocomplete
      v-if="!useTwoPanes"
      :items="items"
      v-model="selectedValues"
      @blur="blur()"
      :search-input="searchDebounced"
      multiple
      item-title="text"
      :item-value="dimension"
      :rules="rules"
      :hint="hint"
      persistent-hint
      :disabled="disabled || readOnly"
      clearable
      clear-icon="fa fa-times"
      :loading="loading"
      :hide-selected="dimension !== 'platform'"
      :custom-filter="dimension !== 'platform' ? null : platformSearchFilter"
    >
      <template v-slot:item="{ props, item }">
        <v-list-item
          v-if="dimension !== 'platform'"
          v-bind="props"
          :title="item.raw.text"
        ></v-list-item>
        <v-list-item v-else v-bind="props" :title="item.raw.text">
          <template #prepend>
            <v-checkbox-btn
              class="ml-n3"
              color="primary"
              :model-value="selectedValues.includes(item.raw[dimension])"
            ></v-checkbox-btn>
          </template>
          <v-list-item-subtitle class="text-caption">
            {{ item.raw.short_name }}
          </v-list-item-subtitle>
        </v-list-item>
      </template>
      <template v-slot:chip="{ props, item }">
        <v-chip
          v-bind="props"
          :closable="!disabled && !readOnly"
          @click:close="
            selectedValues = selectedValues.filter(
              (v) => v !== item.raw[dimension],
            )
          "
        >
          <template v-if="loading">
            <v-progress-circular
              indeterminate
              size="16"
              width="2"
              class="mr-2"
            ></v-progress-circular>
          </template>
          <template v-else>
            {{ item.raw.text }}
          </template>
        </v-chip>
      </template>
    </v-autocomplete>
    <div v-else class="full-width">
      <TwoPaneSelector
        :items="items"
        v-model="selectedValues"
        :item-value="dimension"
        ref="twoPanes"
        :empty-hint="hint"
        :label="label"
        @update:modelValue="blur()"
      >
        <v-text-field
          v-model="searchDebounced"
          :loading="loading"
          :label="$t('labels.search')"
          class="mx-3 mt-3"
          variant="outlined"
          density="compact"
          clearable
        >
          <template #prepend-inner>
            <v-icon size="small" class="mt-1" icon="fa fa-search"></v-icon>
          </template>
        </v-text-field>
      </TwoPaneSelector>
    </div>
  </div>
</template>

<script>
import TwoPaneSelector from "@/components/util/TwoPaneSelector";
import axios from "axios";
import debounce from "lodash/debounce";
import { mapActions } from "vuex";

export default {
  name: "DimensionKeySelector",
  components: { TwoPaneSelector },
  props: {
    queryUrl: { required: true, type: String },
    modelValue: { required: true, type: Array },
    dimension: { required: true, type: String },
    rules: { required: false, type: Array },
    translator: { required: false },
    name: { required: false, default: "" },
    disabled: { required: false, type: Boolean, default: false },
    disabledHint: { required: false, type: String, default: "" },
    readOnly: { required: false, type: Boolean, default: false }, // not exactly disabled, but almost :)
  },
  emits: ["update:modelValue"],

  data() {
    return {
      possibleValues: [],
      possibleValueCount: 0,
      try: null,
      selectedValues: this.modelValue,
      loading: false,
      search: "",
      useTwoPanes: false,
      fetchPossibleValuesCancelTokenSource: null,
      idValidatorCancelTokenSource: null,
      truncated: false,
    };
  },

  computed: {
    possibleValuesUrl() {
      return this.queryUrl + `&dimension=${this.dimension}`;
    },
    locale() {
      return this.$i18n?.locale || "en";
    },
    items() {
      return Array.from(this.possibleValues);
    },
    label() {
      return `${this.name ?? this.dimension}`;
    },
    hint() {
      if (this.disabled || this.readOnly) {
        return "";
      }
      if (!this.truncated) {
        return this.$tc("possible_values", this.possibleValues.length);
      } else {
        return this.$t("possible_values_truncated", {
          showing: this.possibleValues.length,
          total: this.possibleValueCount,
        });
      }
    },
    searchDebounced: {
      get() {
        return this.search;
      },
      set: debounce(function (modelValue) {
        this.search = modelValue;
      }, 500),
    },
  },

  methods: {
    ...mapActions({
      showSnackbar: "showSnackbar",
    }),
    async fetchPossibleValues() {
      let url = this.possibleValuesUrl;
      if (url && this.searchDebounced && this.searchDebounced.length > 0) {
        url += `&q=${this.searchDebounced}`;
      }
      if (url && !this.disabled) {
        if (this.fetchPossibleValuesCancelTokenSource) {
          this.fetchPossibleValuesCancelTokenSource.cancel(
            "new data requested",
          );
        }
        this.fetchPossibleValuesCancelTokenSource = axios.CancelToken.source();
        this.loading = true;
        try {
          let result = await axios.get(url, {
            cancelToken: this.fetchPossibleValuesCancelTokenSource.token,
          });
          this.fetchPossibleValuesCancelTokenSource = null;
          let truncated = result.data.cropped;
          let possibleValueCount = result.data.count;
          let possibleValues = [];
          if (!truncated) {
            possibleValues = Array.isArray(result.data.values)
              ? result.data.values
              : [];
          }
          // if we have .values and it contains stuff that is not in possibleValues, we have to
          // refetch it - it can happen when loading truncated data
          let possiblePks = new Set(
            possibleValues.map((item) => item[this.dimension]),
          );
          let extraValues = this.modelValue.filter(
            (item) =>
              item !== null && item !== undefined && !possiblePks.has(item),
          );
          if (extraValues.length) {
            let pks = extraValues.join(",");
            result = await axios.get(url + `&pks=${pks}`);
            let extraPossibleValues = Array.isArray(result.data.values)
              ? result.data.values
              : [];
            extraPossibleValues.forEach((item) => possibleValues.push(item));
          }
          // we fill the data in once it is all ready in order not to trigger intermittent updates
          this.possibleValues = possibleValues;
          this.possibleValueCount = possibleValueCount;
          this.truncated = truncated;
          // useTwoPanes must be only a one way switch - once we choose to use two panes, we must
          // keep it even if a filter reduces the number of options
          if (this.possibleValueCount > this.possibleValues.length) {
            this.useTwoPanes = true;
          }

          // deal with name translations
          await this.updateTranslator();

          // make sure that values no longer present are not amongst selected
          let pvs = new Set(
            this.possibleValues.map((item) => item[this.dimension]),
          );
          this.selectedValues = this.selectedValues.filter((item) =>
            pvs.has(item),
          );
        } catch (error) {
          if (axios.isCancel(error)) {
            console.debug("Request cancelled");
          } else {
            console.debug("Error", error);
            this.showSnackbar({
              content: `Could not fetch possible ${this.dimension} values: ${error}`,
              color: "error",
            });
          }
        } finally {
          this.loading = false;
        }
      }
    },
    blur() {
      this.$emit("update:modelValue", this.selectedValues);
      this.search = ""; // reset search so that it does not hang around
    },
    platformSearchFilter(itemTitle, queryText, item) {
      const query = (queryText ?? "").toString().toLowerCase();
      if (query === "") return true;
      const text = (item?.raw?.text ?? "").toString().toLowerCase();
      const shortName = (item?.raw?.short_name ?? "").toString().toLowerCase();
      return text.includes(query) || shortName.includes(query);
    },
    async updateTranslator() {
      if (this.translator) {
        await this.translator.prepareTranslation(
          this.possibleValues.map((item) => item[this.dimension]),
        );
        this.possibleValues.forEach((item) => {
          const rec = this.translator.translateKey(item[this.dimension]);
          if (rec && rec.short_name != null) {
            item.short_name = rec.short_name;
          }
          item.text =
            "" +
            (this.translator.translateKeyToString(
              item[this.dimension],
              this.locale,
            ) ?? this.$t("blank_value"));
        });
        this.possibleValues.sort((a, b) => a.text.localeCompare(b.text));
      } else {
        this.possibleValues.forEach(
          (item) => (item["text"] = item[this.dimension]),
        );
        this.possibleValues.sort((a, b) => a.text.localeCompare(b.text));
      }
    },
    async itemIdValidator(ids) {
      if (this.idValidatorCancelTokenSource) {
        this.idValidatorCancelTokenSource.cancel();
      }
      try {
        let pks = ids.join(",");
        this.idValidatorCancelTokenSource = axios.CancelToken.source();
        let resp = await axios.get(this.possibleValuesUrl + `&pks=${pks}`, {
          cancelToken: this.idValidatorCancelTokenSource.token,
        });
        return resp.data.values.map((item) => item[this.dimension]);
      } catch (error) {
        if (axios.isCancel(error)) {
          console.debug("id validation cancelled");
        } else {
          console.debug("error when validating IDs", error);
        }
      } finally {
        this.idValidatorCancelTokenSource = null;
      }
    },
  },

  watch: {
    possibleValuesUrl() {
      this.fetchPossibleValues();
      if (this.useTwoPanes && this.$refs.twoPanes && !this.loading) {
        this.$refs.twoPanes.revalidateSelected(this.itemIdValidator);
      }
    },
    searchDebounced() {
      if (this.useTwoPanes) {
        this.fetchPossibleValues();
      }
    },
    selectedValues() {
      this.$emit("update:modelValue", this.selectedValues);
    },
    disabled() {
      if (!this.disabled) {
        this.fetchPossibleValues();
      }
    },
    readOnly() {
      if (!this.readOnly) {
        this.fetchPossibleValues();
      }
    },
    modelValue() {
      this.selectedValues = this.modelValue;
    },
  },

  async mounted() {
    if (this.readOnly) {
      if (this.translator) {
        await this.translator.prepareTranslation(this.selectedValues);
        this.possibleValues = this.selectedValues.map((id) => {
          let rec = {
            text: this.translator.translateKeyToString(id, this.locale),
          };
          rec[this.dimension] = id;
          return rec;
        });
      }
    } else {
      await this.fetchPossibleValues();
    }
  },
  beforeUnmount() {
    // if the component is unmounted (hidden, etc.) before the request is complete,
    // we need to cancel the request to prevent potential subsequent code to run
    // (and potentially cause errors)
    if (this.fetchPossibleValuesCancelTokenSource) {
      this.fetchPossibleValuesCancelTokenSource.cancel();
    }
    if (this.idValidatorCancelTokenSource) {
      this.idValidatorCancelTokenSource.cancel();
    }
  },
};
</script>

<style scoped lang="scss">
.full-width {
  width: 100%;
}
</style>
