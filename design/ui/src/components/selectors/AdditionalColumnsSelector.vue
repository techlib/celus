<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<template>
  <v-col cols="auto" v-for="column in additionalColumns" :key="column.value">
    <v-checkbox
      v-if="column.value !== 'identifiers'"
      v-model="selectedColumns"
      hide-details
      class="small-checkbox"
      :label="column.label"
      density="compact"
      color="primary"
      :value="column.value"
    />
    <v-checkbox
      v-else
      :model-value="identifierGroupSelected"
      :indeterminate="identifierGroupIndeterminate"
      hide-details
      class="small-checkbox"
      density="compact"
      color="primary"
      @update:model-value="toggleIdentifierColumns"
    >
      <template #label>
        <v-menu location="bottom" :close-on-content-click="false">
          <template #activator="{ props }">
            <v-btn v-bind="props" variant="text" size="x-small" class="pa-0">
              <span class="menu-label">
                {{ column.label }}
              </span>
              <v-icon size="18" opacity="0.7" class="pl-1"
                >fas fa-caret-down</v-icon
              >
            </v-btn>
          </template>
          <v-list class="px-2">
            <v-checkbox
              v-for="item in identifierColumns"
              :key="item.value"
              v-model="selectedColumns"
              :label="item.label"
              :value="item.value"
              hide-details
              density="compact"
              class="small-checkbox"
              color="primary"
            />
          </v-list>
        </v-menu>
      </template>
    </v-checkbox>
  </v-col>
</template>

<script>
import { mapActions, mapState } from "vuex";

export default {
  name: "AdditionalColumnsSelector",
  computed: {
    ...mapState("interest", {
      selectedColumnsStore: (state) => state.selectedColumns,
    }),
    selectedColumns: {
      get() {
        return this.selectedColumnsStore;
      },
      set(value) {
        this.changeSelectedColumns(value);
      },
    },
    additionalColumns() {
      return [
        { value: "pub_type", label: this.$t("title_fields.type") },
        { value: "identifiers", label: this.$t("title_fields.identifiers") },
        { value: "tags", label: this.$t("labels.tags") },
      ];
    },
    identifierColumns() {
      return [
        { value: "isbn", label: this.$t("title_fields.isbn") },
        { value: "issn", label: this.$t("title_fields.issn") },
        { value: "eissn", label: this.$t("title_fields.eissn") },
        { value: "issn_l", label: this.$t("title_fields.issn_l") },
        { value: "doi", label: this.$t("title_fields.doi") },
        {
          value: "proprietary_ids",
          label: this.$t("title_fields.proprietary_ids"),
        },
      ];
    },
    identifierValues() {
      return this.identifierColumns.map((item) => item.value);
    },
    identifierGroupSelected() {
      return this.identifierValues.every((value) =>
        this.selectedColumns.includes(value),
      );
    },
    identifierGroupIndeterminate() {
      const selectedCount = this.identifierValues.filter((value) =>
        this.selectedColumns.includes(value),
      ).length;
      return selectedCount > 0 && selectedCount < this.identifierValues.length;
    },
  },
  methods: {
    ...mapActions("interest", {
      changeSelectedColumns: "changeSelectedColumns",
    }),
    toggleIdentifierColumns(checked) {
      const nextSelected = [...this.selectedColumns];

      if (checked) {
        for (const value of this.identifierValues) {
          if (!nextSelected.includes(value)) {
            nextSelected.push(value);
          }
        }
      } else {
        for (const value of this.identifierValues) {
          const index = nextSelected.indexOf(value);
          if (index !== -1) {
            nextSelected.splice(index, 1);
          }
        }
      }

      this.selectedColumns = nextSelected;
    },
  },
};
</script>

<style lang="scss">
.v-input.small-checkbox {
  margin-top: 0;

  .v-input__slot {
    margin-bottom: 0 !important;
    margin-right: 0.5rem;

    .v-input--selection-controls__input {
      margin-right: 0;
    }
  }

  label {
    font-size: 0.875rem;
  }
}

.menu-label {
  text-transform: capitalize;
  font-size: 14px;
  font-weight: 400;
  opacity: 0.87;
  letter-spacing: 0.0125em;
}
</style>
