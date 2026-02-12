<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<i18n lang="yaml">
en:
  total_interest: Total interest
  number_of_days: Number of days with data
  interest_per_day: Average daily interest
  sushi_status: SUSHI automated harvesting status
  sushi_status_info: Result of download for each automatically harvested report.
  details_here: Details here
  interest_totals: Interest summary
  sushi_overview: SUSHI overview
  coverage_overview: Data coverage overview
  celus_is_hungry: "There is no SUSHI. CELUS is hungry! Please feed it some SUSHI."
  go_to_sushi: Go to SUSHI management

cs:
  total_interest: Celkový zájem
  number_of_days: Počet dní s daty
  interest_per_day: Průměrný denní zájem
  sushi_status: Stav automatického stahování SUSHI
  sushi_status_info: Souhrn výsledku stahování pro všechny automaticky sklízené reporty.
  details_here: Podrobnosti zde
  interest_totals: Celkový zájem
  sushi_overview: Přehled SUSHI
  coverage_overview: Přehled pokrytí daty
  celus_is_hungry: "Není dostupné SUSHI. CELUS je hladový! Prosím nakrmte ho SUSHI."
  go_to_sushi: Jít na správu SUSHI
</i18n>

<template>
  <!-- <IntroPage v-if="loggedIn && showIntro"></IntroPage> -->
  <v-container fluid v-if="organizationId" class="pa-0 pa-sm-2">
    <!-- <v-row>
      <v-col>
        <h1 v-text="$t('pages.dashboard')"></h1>
      </v-col>
    </v-row> -->
    <v-row>
      <v-col cols="12" lg="6">
        <v-card min-height="480">
          <v-card-title class="float-left pt-5">{{
            $t("interest")
          }}</v-card-title>
          <v-card-text class="pt-3">
            <APIChart
              v-if="interestReportType"
              :organization="organizationId"
              primary-dimension="date"
              :report-type-id="interestReportType.pk"
              secondary-dimension="metric"
              raw-report-type
              stack
              dashboard-chart
              fill-date-range
              show-reporting-link
            >
            </APIChart>
          </v-card-text>
        </v-card>
      </v-col>
      <v-col v-if="showAdminStuff" cols="12" lg="6">
        <v-card min-height="480">
          <v-card-title class="float-left">
            {{ $t("sushi_status") }}
          </v-card-title>
          <v-card-text class="pt-3">
            <div class="text-right">
              <v-btn-toggle
                v-model="sushiMonth"
                mandatory="force"
                density="compact"
                variant="outlined"
              >
                <v-btn
                  v-for="month in sushiMonths"
                  :key="month"
                  :value="month"
                  >{{ month }}</v-btn
                >
              </v-btn-toggle>
            </div>
            <br />
            <SushiStatusChart
              :month="sushiMonth"
              :organization-id="organizationId"
            >
              <template #no-data>
                <div class="text-center align-self-center">
                  <img
                    src="@/assets/hungry-celus-240.png"
                    alt="Hungry CELUS"
                    style="width: 60%; max-width: 240px; height: auto"
                    class="pt-4"
                  />
                  <div>{{ $t("celus_is_hungry") }}</div>
                  <div class="pt-8">
                    <v-btn
                      color="primary"
                      :to="{ name: 'sushi-credentials-list' }"
                    >
                      {{ $t("go_to_sushi") }}
                    </v-btn>
                  </div>
                </div>
              </template>
              <template #data-footer>
                <div class="font-weight-light pt-6">
                  <span v-text="$t('sushi_status_info')" class="pr-1"></span>
                  <span>
                    <router-link
                      :to="{
                        name: 'sushi-monthly-overview',
                        query: { month: sushiMonth },
                      }"
                    >
                      <span v-text="$t('details_here')"></span>
                    </router-link>
                  </span>
                </div>
              </template>
            </SushiStatusChart>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>
    <v-row class="align-stretch">
      <v-col cols="auto">
        <v-card height="100%" min-height="320px">
          <v-card-title>{{ $t("interest_totals") }}</v-card-title>
          <v-card-text>
            <div
              v-if="totalInterestData"
              class="text-center ma-5"
              style="color: rgba(0, 0, 0, 0.6)"
            >
              <div v-text="$t('total_interest')"></div>
              <div
                class="text-h4"
                v-text="formatInteger(totalInterestData.interest_sum)"
              ></div>
              <div class="mt-8" v-text="$t('number_of_days')"></div>
              <div
                class="text-h5"
                v-text="formatInteger(totalInterestData.days)"
              ></div>
              <div class="mt-8" v-text="$t('interest_per_day')"></div>
              <div
                class="text-h4"
                v-text="
                  smartFormatFloat(
                    totalInterestData.interest_sum / totalInterestData.days,
                  )
                "
              ></div>
            </div>
            <div v-else class="d-flex justify-center align-start">
              <LargeSpinner></LargeSpinner>
            </div>
          </v-card-text>
        </v-card>
      </v-col>
      <v-col v-if="showAdminStuff" cols="auto">
        <v-card height="100%" min-height="320" min-width="200">
          <v-card-title>{{ $t("sushi_overview") }}</v-card-title>
          <v-card-text>
            <SushiStatsDashboardWidget
              class="mx-3 mt-5"
            ></SushiStatsDashboardWidget>
          </v-card-text>
        </v-card>
      </v-col>
      <v-col cols="auto">
        <v-card height="100%" min-height="320" min-width="200">
          <v-card-title>{{ $t("coverage_overview") }}</v-card-title>
          <v-card-text>
            <OverallCoverageDashboardWidget></OverallCoverageDashboardWidget>
          </v-card-text>
        </v-card>
      </v-col>
      <v-col
        cols="auto"
        v-for="interestGroup in this.interestGroupTitlesSorted"
        :key="interestGroup.short_name"
        class="top-col"
      >
        <v-lazy min-height="320" transition="fade-transition">
          <TopTenDashboardWidget
            :request-base="titleInterestTopRequest(interestGroup)"
            :interest-group="interestGroup"
            :pub-types="pubTypesForInterestGroup(interestGroup.short_name)"
          >
          </TopTenDashboardWidget>
        </v-lazy>
      </v-col>
    </v-row>
  </v-container>
</template>

<script>
import TopTenDashboardWidget from "@/components/TopTenDashboardWidget";
import APIChart from "@/components/charts/APIChart";
import SushiStatusChart from "@/components/charts/SushiStatusChart";
import SushiStatsDashboardWidget from "@/components/sushi/SushiStatsDashboardWidget";
import LargeSpinner from "@/components/util/LargeSpinner";
import { ymDateFormat } from "@/libs/dates";
import { formatInteger, smartFormatFloat } from "@/libs/numbers";
import { pubTypes } from "@/libs/pub-types";
import cancellation from "@/mixins/cancellation";
import OverallCoverageDashboardWidget from "@/pages/OverallCoverageDashboardWidget.vue";
import addDays from "date-fns/addDays";
import startOfMonth from "date-fns/startOfMonth";
import { mapActions, mapGetters, mapState } from "vuex";

export default {
  name: "DashboardPage",

  mixins: [cancellation],

  components: {
    OverallCoverageDashboardWidget,
    SushiStatsDashboardWidget,
    SushiStatusChart,
    TopTenDashboardWidget,
    LargeSpinner,
    APIChart,
  },

  data() {
    const lastMonth = ymDateFormat(addDays(startOfMonth(new Date()), -15));
    const monthBeforeLast = ymDateFormat(
      addDays(startOfMonth(new Date()), -45),
    );
    return {
      sushiMonths: [lastMonth, monthBeforeLast],
      sushiMonth: lastMonth,
    };
  },

  computed: {
    ...mapState({ organizationId: "selectedOrganizationId" }),
    ...mapState("interest", [
      "interestGroups",
      "interestReportType",
      "totalInterestData",
    ]),
    ...mapGetters({
      dateRangeStart: "dateRangeStartText",
      dateRangeEnd: "dateRangeEndText",
      loggedIn: "loggedIn",
      showAdminStuff: "showAdminStuff",
    }),
    interestGroupTitlesSorted() {
      let igs = this.interestGroups.filter(
        (item) => item.short_name !== "other",
      );
      if (igs) {
        igs = igs.sort((a, b) => a.position > b.position);
      }
      return igs.map((item) => ({
        ...item,
        itemBased: item.short_name === "multimedia",
      }));
    },
    totalInterestRequest() {
      return this.organizationId
        ? {
            url: `/api/organization/${this.organizationId}/interest/`,
            params: { start: this.dateRangeStart, end: this.dateRangeEnd },
            component: this._cid,
          }
        : null;
    },
  },

  methods: {
    ...mapActions("interest", [
      "fetchInterestGroups",
      "fetchInterestReportType",
      "fetchTotalInterest",
    ]),
    formatInteger,
    smartFormatFloat,

    titleInterestTopRequest(interestGroup) {
      const base = `/api/organization/${this.organizationId}`;
      const url = interestGroup.itemBased
        ? "/top-item-interest"
        : "/top-title-interest";
      return {
        url: `${base}${url}/`,
        params: { start: this.dateRangeStart, end: this.dateRangeEnd },
      };
    },
    pubTypesForInterestGroup(igShortName) {
      if (igShortName.indexOf("full_text") > -1) {
        let all = { text: "pub_type.all", value: "", icon: "fa fa-expand" };
        return [
          all,
          ...pubTypes
            .filter((item) => "BJ".indexOf(item.code) > -1)
            .map((item) => {
              return { text: item.title, icon: item.icon, value: item.code };
            }),
        ];
      }
      return [];
    },
  },

  mounted() {
    this.fetchInterestReportType(this._cid);
    this.fetchInterestGroups(this._cid);
    this.fetchTotalInterest(this.totalInterestRequest);
  },

  watch: {
    totalInterestRequest() {
      this.fetchTotalInterest(this.totalInterestRequest);
    },
  },
};
</script>

<style scoped lang="scss">
table.dashboard {
  width: 100%;

  th {
    text-align: left;
    padding-right: 1rem;
  }

  td {
    text-align: right;
  }
}

.top-col {
  min-width: 400px;
}
</style>
