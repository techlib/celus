<i18n lang="yaml" src="@/locales/sources.yaml"></i18n>

<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<template>
  <v-autocomplete
    :items="platforms"
    item-value="pk"
    :item-title="multiple ? 'short_name' : 'name'"
    :label="shownLabel"
    v-model="selectedPlatform"
    :loading="loading"
    clearable
    :custom-filter="filter"
    :height="height"
    ref="platformSelector"
    :clear-icon="isClearIcon ? 'fas fa-times' : null"
    :density="density"
    :menu-props="{ eager: true }"
    :return-object="returnObject"
    :multiple="multiple"
    :chips="multiple"
    :small-chips="multiple"
    :closable-chips="multiple"
    :style="style"
    :hide-details="hideDetails"
  >
    <template v-slot:item="{ props, item }">
      <v-list-item v-bind="props" title="">
        <template #prepend v-if="multiple">
          <v-checkbox-btn
            :model-value="isSelected(item.raw)"
            color="primary"
            class="ml-n3"
          ></v-checkbox-btn>
        </template>
        <v-list-item-title>
          <ItemBadge v-if="badge" :item="item.raw" tag="span"></ItemBadge>
          <span v-else>{{ item.raw.name }}</span>
        </v-list-item-title>
        <v-list-item-subtitle class="text-caption">
          {{ item.raw.short_name }}
        </v-list-item-subtitle>
      </v-list-item>
    </template>
    <template #prepend-item>
      <slot name="prepend"></slot>
    </template>
  </v-autocomplete>
</template>

<script>
import ItemBadge from "@/components/util/ItemBadge";
import { all } from "mathjs";

export default {
  name: "PlatformSelector",

  components: {
    ItemBadge,
  },

  props: {
    platforms: { type: Array, required: true },
    badge: { default: true, type: Boolean },
    loading: { default: false, type: Boolean },
    modelValue: { default: null, type: [Number, Object, Array] },
    label: { default: null, type: String },
    returnObject: { default: false, type: Boolean },
    height: { default: null, type: [Number, String] },
    density: { default: "default", type: String },
    isClearIcon: { default: true, type: Boolean },
    multiple: { default: false, type: Boolean },
    style: { default: null, type: [String, Object] },
    hideDetails: { default: false, type: Boolean },
  },

  data() {
    return {
      selectedPlatform: this.modelValue,
    };
  },

  computed: {
    shownLabel() {
      return this.label || this.$t("title_fields.select_platform");
    },
  },

  methods: {
    all() {
      return all;
    },
    filter(itemTitle, queryText, item) {
      const text = item.raw.name.toLowerCase();
      const shortName = item.raw.short_name.toLowerCase();
      const query = queryText.toLowerCase();
      return text.includes(query) || shortName.includes(query);
    },
    validate() {
      this.$refs.platformSelector.validate();
    },
    isSelected(itemRaw) {
      if (!this.multiple) {
        return false;
      }
      const selected = Array.isArray(this.selectedPlatform)
        ? this.selectedPlatform
        : [];
      const pk = itemRaw?.pk;
      if (pk == null) {
        return false;
      }
      return this.returnObject
        ? selected.some((p) => p?.pk === pk)
        : selected.includes(pk);
    },
  },

  watch: {
    selectedPlatform() {
      this.$emit("update:modelValue", this.selectedPlatform);
    },
    modelValue() {
      this.selectedPlatform = this.modelValue;
    },
  },
};
</script>
