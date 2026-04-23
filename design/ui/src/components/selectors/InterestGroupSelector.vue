<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<template>
  <v-container fluid>
    <v-row density="compact">
      <v-col cols="auto" class="mt-1 pe-0">
        <span :class="titleClass">{{ $t("interest_types") }}:</span>
      </v-col>
      <v-col cols="auto" v-for="ig in interestGroups" :key="ig.pk">
        <v-checkbox
          v-model="selectedGroups"
          class="small-checkbox"
          :label="ig.name"
          density="compact"
          hide-details
          color="primary"
          :value="ig.short_name"
        ></v-checkbox>
      </v-col>
      <v-divider
        length="32px"
        class="mt-3 ms-3 me-2"
        v-if="optionalColumnsRowRules"
        opacity="0.3"
        vertical
      ></v-divider>
      <v-col cols="auto" class="mt-1 pe-0" v-if="optionalColumnsRowRules">
        <span :class="titleClass">{{ $t("additional_columns") }}:</span>
      </v-col>
      <AdditionalColumnsSelector v-if="optionalColumnsRowRules" />
    </v-row>
    <v-divider
      class="mt-3 mb-3"
      v-if="optionalColumnsRules"
      opacity="0.3"
    ></v-divider>
    <v-row density="compact" v-if="optionalColumnsRules">
      <v-col cols="auto" class="mt-1 pe-0">
        <span :class="titleClass">{{ $t("additional_columns") }}:</span>
      </v-col>
      <AdditionalColumnsSelector />
    </v-row>
  </v-container>
</template>

<script>
import AdditionalColumnsSelector from "@/components/selectors/AdditionalColumnsSelector";
import { useDisplay } from "vuetify";
import { mapActions, mapState } from "vuex";
export default {
  name: "InterestGroupSelector",
  components: {
    AdditionalColumnsSelector,
  },
  props: {
    titleClass: { default: "font-weight-light text-body-2", type: String },
    optionalColumns: { default: false, type: Boolean },
  },
  data() {
    return {
      loading: false,
    };
  },
  setup() {
    const { width } = useDisplay();
    return { width };
  },
  computed: {
    ...mapState({
      interestGroups: (state) => state.interest.interestGroups,
      selectedGroupsStore: (state) => state.interest.selectedGroups,
    }),
    selectedGroups: {
      get: function () {
        return this.selectedGroupsStore;
      },
      set: function (value) {
        this.changeSelectedGroups(value);
      },
    },
    customBreakpoint() {
      return this.width <= 1740;
    },
    optionalColumnsRowRules() {
      return this.optionalColumns && !this.customBreakpoint;
    },
    optionalColumnsRules() {
      return this.optionalColumns && this.customBreakpoint;
    },
  },
  methods: {
    ...mapActions("interest", {
      changeSelectedGroups: "changeSelectedGroups",
    }),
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
</style>
