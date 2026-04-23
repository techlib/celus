<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<i18n lang="yaml">
en:
  default: Platform overview - default view
  view: View

cs:
  default: Přehled platforem - výchozí pohled
  view: Pohled
</i18n>

<template>
  <v-container fluid>
    <v-row>
      <v-col class="pb-0" cols="auto">
        <h2>{{ $t("pages.platforms") }}</h2>
      </v-col>
      <v-col cols="auto">
        <v-select
          v-model="viewId"
          :items="views"
          :label="$t('view')"
          variant="outlined"
          density="compact"
          item-title="text"
        >
          <template #item="{ props }">
            <v-list-item v-bind="props"> </v-list-item>
          </template>
        </v-select>
      </v-col>
      <v-spacer></v-spacer>
      <v-col
        v-if="showAdminStuff"
        cols="auto"
        class="d-none d-sm-block pb-0 pt-4"
      >
        <v-container fluid class="py-0 pr-0">
          <v-row>
            <v-col cols="auto">
              <ManualUploadButton color="defaultButton"></ManualUploadButton>
            </v-col>
            <v-col cols="auto">
              <AddAnnotationButton
                color="defaultButton"
                @update="refreshAnnotations()"
              ></AddAnnotationButton>
            </v-col>
          </v-row>
        </v-container>
      </v-col>
    </v-row>
    <v-row>
      <v-col class="py-0">
        <AnnotationsWidget
          :allow-add="showAdminStuff"
          ref="annotWidget"
          class="pt-4"
        ></AnnotationsWidget>
      </v-col>
    </v-row>
    <v-row v-show="viewId === 0 && viewType !== 'chart'">
      <v-col>
        <InterestGroupSelector></InterestGroupSelector>
      </v-col>
    </v-row>
    <v-row>
      <v-col>
        <PlatformOverviewWidget
          ref="overviewWidget"
          v-show="viewId === 0"
          @loaded="overviewLoaded"
          @view-type="viewType = $event"
        ></PlatformOverviewWidget>
        <v-card v-show="viewId > 0" class="full_screen">
          <v-card-text class="full_screen">
            <FlexiTableOutput
              ref="flexiTableWidget"
              context-override-organization
              context-override-dates
              interactive-context-override
            ></FlexiTableOutput>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>
  </v-container>
</template>

<script>
import AddAnnotationButton from "@/components/AddAnnotationButton";
import AnnotationsWidget from "@/components/AnnotationsWidget";
import ManualUploadButton from "@/components/ManualUploadButton";
import FlexiTableOutput from "@/components/reporting/FlexiTableOutput";
import InterestGroupSelector from "@/components/selectors/InterestGroupSelector";
import { FlexiReport } from "@/libs/flexi-reports";
import cancellation from "@/mixins/cancellation";
import PlatformOverviewWidget from "@/pages/PlatformOverviewWidget";
import { mapActions, mapGetters, mapState } from "vuex";

export default {
  name: "PlatformListPage",

  mixins: [cancellation],

  components: {
    FlexiTableOutput,
    PlatformOverviewWidget,
    ManualUploadButton,
    AnnotationsWidget,
    AddAnnotationButton,
    InterestGroupSelector,
  },

  data() {
    return {
      loading: false,
      reports: [],
      viewId: 0,
      viewType: "",
    };
  },

  computed: {
    ...mapState({
      selectedOrganizationId: "selectedOrganizationId",
    }),
    ...mapGetters({
      showAdminStuff: "showAdminStuff",
      allowUserCreatePlatforms: "allowUserCreatePlatforms",
    }),
    ...mapGetters("interest", {
      activeInterestGroups: "selectedGroupObjects",
    }),
    views() {
      return [
        { text: this.$t("default"), value: 0 },
        ...this.allReports.map((report) => {
          return { text: report.name, value: report.pk };
        }),
      ];
    },
    selectedReport() {
      if (this.viewId === 0) {
        return null;
      }
      return this.reports.find((report) => report.pk === this.viewId);
    },
    allReports() {
      return this.reports;
    },
  },

  methods: {
    ...mapActions({
      showSnackbar: "showSnackbar",
    }),
    async loadStoredReports() {
      this.loading = true;
      let { response, error } = await this.http({
        url: "/api/flexible-report/?primary_dimension=platform",
      });
      if (!error) {
        this.reports = response.data;
        this.reports.sort((a, b) => a.name.localeCompare(b.name));
      } else {
        this.showSnackbar({
          content: "Could not load the list of stored reports",
          color: "error",
        });
      }
      this.loading = false;
    },
    refreshAnnotations() {
      this.$refs.annotWidget.fetchAnnotations();
      if (this.$refs.overviewWidget) {
        this.$refs.overviewWidget.refreshAnnotations();
      }
    },
    overviewLoaded() {
      this.loadStoredReports();
    },
  },

  watch: {
    async viewId() {
      if (this.viewId > 0 && this.selectedReport) {
        let report = await FlexiReport.fromAPIObject(
          this.selectedReport,
          this.reportTypeMap,
        );
        await this.$refs.flexiTableWidget.updateOutput(report);
      }
    },
  },
};
</script>

<style lang="scss" scoped>
.full_screen {
  z-index: 1001;
}
</style>
