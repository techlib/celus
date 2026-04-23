<i18n lang="yaml">
en:
  multiplatform_titles: Titles available from more than one platform
  no_overlap_titles: There are no titles available from more than one platform

cs:
  multiplatform_titles: Tituly dostupné na více než jedné platformě
  no_overlap_titles: Nebyly nalezeny žádné tituly dostupné na více platformách
</i18n>

<template>
  <v-container fluid>
    <section v-if="selectedOrganizationId">
      <v-row>
        <v-col class="pb-0" cols="auto">
          <h2>{{ $t("multiplatform_titles") }}</h2>
        </v-col>
      </v-row>
      <v-row>
        <AdditionalColumnsSelector></AdditionalColumnsSelector>
      </v-row>
      <TitleList
        :url="titleListURL"
        titles-on-multiple-platforms
        order-interest="platform_count"
        :no-data-text="$t('no_overlap_titles')"
      ></TitleList>
    </section>
  </v-container>
</template>

<script>
import TitleList from "@/components/TitleList";
import AdditionalColumnsSelector from "@/components/selectors/AdditionalColumnsSelector.vue";
import { mapActions, mapGetters, mapState } from "vuex";

export default {
  name: "OverlapAnalysisPage",
  components: {
    TitleList,
    AdditionalColumnsSelector,
  },
  props: {},
  data() {
    return {};
  },
  computed: {
    ...mapGetters({
      dateRangeStart: "dateRangeStartText",
      dateRangeEnd: "dateRangeEndText",
    }),
    ...mapState({
      selectedOrganizationId: "selectedOrganizationId",
    }),
    titleListURL() {
      return `/api/organization/${this.selectedOrganizationId}/titles-on-multiple-platforms/?start=${this.dateRangeStart}&end=${this.dateRangeEnd}`;
    },
  },
  methods: {
    ...mapActions({
      showSnackbar: "showSnackbar",
    }),
  },
};
</script>

<style scoped lang="scss">
.thin {
  font-weight: 300;
}
</style>
