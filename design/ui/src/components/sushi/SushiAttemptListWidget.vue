<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<i18n lang="yaml" src="@/locales/dialog.yaml"></i18n>

<i18n lang="yaml">
en:
  sushi_fetch_attempts: SUSHI fetch attempts
  timestamp: Time of attempt
  show_raw_data: Show raw data
  show_chart: Show charts
  data_file: Data file
  used_url: Used URL
  history: Show all harvest attempts for this month and report.
  older_version: The harvest attempt was made with an older version of the credentials.
  current_version: The harvest attempt was made with the current version of the credentials.
  attempt_count: Attempt count
  version: Version
  harvested_month: Harvested month

cs:
  sushi_fetch_attempts: Pokusy o stažení SUSHI
  timestamp: Čas pokusu
  show_raw_data: Zobrazit data
  show_chart: Zobrazit grafy
  data_file: Datový soubor
  used_url: Použitá URL
  history: Zobrazit všechny pokusy o stažení pro tento měsíc a report.
  older_version: Tento pokus o stažení byl proveden se starší verzí přihlašovacích údajů.
  current_version: Tento pokus o stažení byl proveden s aktuální verzí přihlašovacích údajů.
  attempt_count: Počet pokusů
  version: Verze
  harvested_month: Stahovaný měsíc
</i18n>

<template>
  <v-card>
    <v-card-title v-if="!hideTitle">{{
      $t("sushi_fetch_attempts")
    }}</v-card-title>
    <v-card-text class="pb-0">
      <v-container fluid>
        <v-row v-if="!intentionId">
          <v-col cols="12" md="6">
            <SushiCredentialsOverviewHeaderWidget
              v-if="credentials"
              :credentials-name="credentials.title"
              :organization="credentials.organization"
              :platform="credentials.platform"
              :counter-version="credentials.counter_version"
            ></SushiCredentialsOverviewHeaderWidget>
          </v-col>
          <v-spacer></v-spacer>
          <v-col cols="12" md="6" lg="4" xl="3" class="mt-n4">
            <MonthEntry
              v-if="!month"
              v-model="monthFilter"
              @update:modelValue="page = 1"
              :label="$t('harvested_month')"
            />
            <v-autocomplete
              v-if="!counterReportId"
              density="comfortable"
              v-model="counterReportFilter"
              :items="counterReportsSorted"
              :label="$t('labels.report_type')"
              item-title="code"
              item-value="id"
              :loading="loadingCounterReports"
              clearable
            >
              <template #prepend>
                <v-icon color="#aaaaaa">far fa-folder-open</v-icon>
              </template>
              <template #item="{ props, item }">
                <v-list-item v-bind="props" title>
                  <template v-slot:default>
                    <SushiReportIndicator
                      :report="item.raw"
                      show-name
                    ></SushiReportIndicator>
                  </template>
                </v-list-item>
              </template>

              <template #selection="{ item }">
                <SushiReportIndicator
                  :report="item.raw"
                  show-name
                ></SushiReportIndicator>
              </template>
            </v-autocomplete>
          </v-col>
        </v-row>
        <v-row>
          <v-col>
            <v-data-table-server
              :items="attempts"
              :headers="headers"
              v-model:expanded="expandedRows"
              item-key="pk"
              item-value="pk"
              v-model:sort-by="currentOrderBy"
              v-model:items-per-page="pageSize"
              :loading="loading"
              :items-per-page-options="[5, 10, 25]"
              :items-length="attemptCount"
              v-model:page="page"
              density="default"
            >
              <template #headers="{ columns }">
                <TableCustomSort
                  :columns="columns"
                  v-model:externalOrderBy="currentOrderBy"
                />
              </template>
              <template #item.data-table-expand="{ item }">
                <v-btn
                  icon
                  variant="text"
                  size="small"
                  @click="toggleExpand(item)"
                >
                  <v-icon>
                    {{
                      expandedRows.includes(item.pk)
                        ? "fas fa-caret-down"
                        : "fas fa-caret-right"
                    }}
                  </v-icon>
                </v-btn>
              </template>

              <template #item.status="{ item }">
                <SushiFetchIntentionStateIcon
                  :intention="{ attempt: item }"
                ></SushiFetchIntentionStateIcon>
              </template>
              <template #item.timestamp="{ item }">
                <span v-html="formatDateTime(item.timestamp)"></span>
              </template>
              <template #item.start_date="{ item }">
                {{ anyDateToYm(item.start_date) }}
              </template>
              <template #expanded-row="{ item, columns }">
                <tr class="item_expanded_space">
                  <td :colspan="columns.length">
                    <v-container fluid>
                      <v-row class="align-center py-4">
                        <v-col cols="12" lg="8" xl="9">
                          <div class="d-flex" v-if="item.log">
                            <div class="font-weight-bold pr-2">
                              {{ $t("title_fields.log") }}:
                            </div>
                            <div class="pre">
                              {{ item.log }}
                            </div>
                          </div>
                          <!-- extracted data -->
                          <AttemptExtractedData
                            :attempt="item"
                            :counter-report-version="
                              item.counter_report_version
                            "
                          />
                        </v-col>
                        <v-col
                          cols="6"
                          lg="2"
                          xl="1"
                          class="ml-auto"
                          v-if="!!item.used_url"
                        >
                          <a :href="item.used_url" target="_blank">
                            {{ $t("used_url") }}
                            <v-icon size="x-small" class="ms-1 mb-2"
                              >fa fa-external-link-alt</v-icon
                            >
                          </a>
                        </v-col>
                        <v-col cols="6" lg="2" class="ml-auto">
                          <a
                            v-if="item.data_file"
                            :href="item.data_file"
                            target="_blank"
                          >
                            {{ $t("data_file") }}</a
                          ><span class="caption">
                            ({{ filesize(item.file_size) }})</span
                          >
                          <ValidatorUploadButton
                            :fetch-attempt-id="item.pk"
                            color="info"
                          />
                        </v-col>
                      </v-row>
                    </v-container>
                  </td>
                </tr>
              </template>

              <template #item.modified="{ item }">
                <v-tooltip location="bottom">
                  <template v-slot:activator="{ props }">
                    <v-icon
                      size="small"
                      v-bind="props"
                      :color="item.modified ? '#aaaaaa' : 'success'"
                      >{{
                        item.modified ? "fa fa-hourglass" : "fas fa-check"
                      }}</v-icon
                    >
                  </template>
                  <span>{{
                    item.modified ? $t("older_version") : $t("current_version")
                  }}</span>
                </v-tooltip>
              </template>

              <template #item.related_count="{ item }">
                <v-tooltip
                  location="bottom"
                  v-if="
                    !intentionId && !showingHistory && item.related_count > 1
                  "
                >
                  <template v-slot:activator="{ props }">
                    <v-btn
                      icon
                      variant="text"
                      size="small"
                      color="secondary"
                      v-bind="props"
                      @click.stop="
                        selectedIntention = item;
                        showHistory = true;
                      "
                    >
                      <v-icon size="small">fas fa-history</v-icon>
                    </v-btn>
                  </template>
                  <span>{{ $t("history") }}</span>
                </v-tooltip>
                <span>{{ item.related_count }}</span>
              </template>

              <template #item.actions="{ item }">
                <v-tooltip location="bottom" v-if="item.import_batch">
                  <template v-slot:activator="{ props }">
                    <v-btn
                      icon
                      size="small"
                      color="secondary"
                      @click.stop="
                        selectedBatch = item.import_batch;
                        dialogType = 'data';
                        showBatchDialog = true;
                      "
                      v-bind="props"
                      variant="text"
                    >
                      <v-icon size="small">fa fa-microscope</v-icon>
                    </v-btn>
                  </template>
                  <span>{{ $t("show_raw_data") }}</span>
                </v-tooltip>
                <v-tooltip location="bottom" v-if="item && item.import_batch">
                  <template v-slot:activator="{ props }">
                    <v-btn
                      icon
                      variant="text"
                      size="small"
                      color="secondary"
                      @click.stop="
                        selectedBatch = item.import_batch;
                        dialogType = 'chart';
                        showBatchDialog = true;
                      "
                      v-bind="props"
                    >
                      <v-icon size="small">fas fa-chart-bar</v-icon>
                    </v-btn>
                  </template>
                  <span>{{ $t("show_chart") }}</span>
                </v-tooltip>
              </template>
            </v-data-table-server>
          </v-col>
        </v-row>
      </v-container>
    </v-card-text>
    <v-card-actions>
      <v-spacer></v-spacer>
      <v-btn
        @click="$emit('close')"
        variant="elevated"
        color="defaultButton"
        class="mb-3 mr-4"
        >{{ $t("close") }}</v-btn
      >
    </v-card-actions>
    <v-dialog v-model="showBatchDialog" v-if="showBatchDialog">
      <v-card>
        <v-card-text class="pb-0">
          <div class="pt-5">
            <AccessLogList
              v-if="dialogType === 'data'"
              :import-batch="selectedBatch"
            ></AccessLogList>
            <ImportBatchChart
              v-else-if="dialogType === 'chart'"
              :import-batch-id="selectedBatch"
            ></ImportBatchChart>
          </div>
        </v-card-text>
        <v-card-actions>
          <v-spacer></v-spacer>
          <v-btn
            @click="showBatchDialog = false"
            class="mb-3 mr-4"
            variant="elevated"
            color="defaultButton"
            >{{ $t("actions.close") }}</v-btn
          >
        </v-card-actions>
      </v-card>
    </v-dialog>
    <v-dialog
      v-model="showHistory"
      v-if="showHistory && !intentionId"
      max-width="90%"
    >
      <SushiAttemptListWidget
        :hide-title="true"
        :month="selectedIntention.start_date"
        :counter-report-id="selectedIntention.counter_report"
        :credentials-id="selectedIntention.credentials"
        :default-order-by="[{ key: 'timestamp', order: 'desc' }]"
        @close="
          selectedIntention = null;
          showHistory = false;
        "
      >
      </SushiAttemptListWidget>
    </v-dialog>
  </v-card>
</template>

<script>
import AttemptExtractedData from "@/components/sushi/AttemptExtractedData";
import SushiCredentialsOverviewHeaderWidget from "@/components/sushi/SushiCredentialsOverviewHeaderWidget";
import SushiFetchIntentionStateIcon from "@/components/sushi/SushiFetchIntentionStateIcon";
import SushiReportIndicator from "@/components/sushi/SushiReportIndicator";
import MonthEntry from "@/components/util/MonthEntry";
import ValidatorUploadButton from "@/components/validator/ValidatorUploadButton.vue";
import { anyDateToYm, isoDateTimeFormatSpans } from "@/libs/dates";
import axios from "axios";
import { filesize } from "filesize";
import { mapActions } from "vuex";
import AccessLogList from "../AccessLogList";
import ImportBatchChart from "../ImportBatchChart";
import TableCustomSort from "../tables/TableCustomSort.vue";

export default {
  name: "SushiAttemptListWidget",
  components: {
    AttemptExtractedData,
    SushiFetchIntentionStateIcon,
    AccessLogList,
    ImportBatchChart,
    MonthEntry,
    SushiCredentialsOverviewHeaderWidget,
    TableCustomSort,
    ValidatorUploadButton,
    SushiReportIndicator,
  },
  props: {
    hideTitle: { required: false, default: false },
    latest: { required: false, default: null },
    credentials: { required: false },
    // credentialsId is only given when listing attempt history of a specified intention
    // in such case, we should not show the history button and number of attempts in the header
    credentialsId: { required: false },
    intentionId: { required: false },
    counterReportId: { required: false },
    month: { required: false },
    counterVersion: { required: false },
    defaultOrderBy: {
      required: false,
      default: [{ key: "start_date", order: "desc" }],
    },
  },
  data() {
    return {
      loadingCounterReports: false,
      counterReports: [],
      attempts: [],
      expandedRows: [],
      attemptCount: 0,
      currentOrderBy: [],
      pageSize: 5,
      page: 1,
      showBatchDialog: false,
      selectedBatch: null,
      selectedIntention: null,
      showHistory: false,
      dialogType: "",
      loading: false,
      monthFilter: "",
      counterReportFilter: null,
      orderingRemap: new Map([["counter_report_code", "counter_report__code"]]),
    };
  },
  computed: {
    showingHistory() {
      // are we showing the history of a specific intention?
      return this.credentialsId;
    },
    listUrl() {
      if (this.intentionId) {
        return `/api/attempts/?intention=${this.intentionId}`;
      }

      const credentialsId = this.credentialsId || this.credentials?.pk;
      if (!credentialsId) {
        return "";
      }
      let base = `/api/attempts/?format=json&credentials=${credentialsId}`;

      if (this.month) {
        // fixed month
        base += `&month=${this.month}`;
      } else {
        if (this.monthFilter) {
          base += `&month=${this.monthFilter}`;
        }
      }

      if (this.counterReportId) {
        // fixed report code
        base += `&report=${this.counterReportId}`;
      } else {
        if (this.counterReportFilter) {
          base += `&report=${this.counterReportFilter}`;
        }
      }

      if (this.latest != null) {
        base += `&latest=${this.latest}`;
      }

      // sorting
      base += `&page_size=${this.pageSize}&page=${this.page}`;
      const orderBy = this.currentOrderBy;
      if (orderBy.length) {
        // some order_by's have to be remapped for the backend to understand it
        let order_by_param =
          typeof orderBy === "object" ? orderBy[0].key : orderBy;
        if (this.orderingRemap.has(order_by_param))
          order_by_param = this.orderingRemap.get(order_by_param);
        base += `&order_by=${order_by_param}`;
        base += `&desc=${orderBy[0].order == "desc"}`;
      }
      return base;
    },
    headers() {
      let ret = [
        {
          title: "",
          value: "data-table-expand",
          align: "start",
          sortable: false,
        },
        {
          title: this.$t("title_fields.status"),
          value: "status",
          sortable: false,
        },
        {
          title: this.$t("version"),
          value: "modified",
          sortable: false,
          align: "center",
        },
        {
          title: this.$t("timestamp"),
          value: "timestamp",
          key: "timestamp",
          order: "reverse",
        },
        {
          title: this.$t("month"),
          value: "start_date",
          key: "start_date",
          order: "reverse",
        },
        {
          title: this.$t("title_fields.error_code"),
          value: "error_code",
          key: "error_code",
        },
        {
          title: this.$t("report"),
          value: "counter_report_code",
          key: "counter_report_code",
        },
      ];
      if (!this.showingHistory) {
        ret.push({
          title: this.$t("attempt_count"),
          value: "related_count",
          key: "related_count",
          align: "end",
        });
      }
      ret.push({
        title: this.$t("title_fields.actions"),
        value: "actions",
        key: "actions",
        sortable: false,
        width: "175px",
        align: "end",
      });
      return ret;
    },
    counterReportsSorted() {
      let reports = [...this.counterReports];
      reports.sort((a, b) => {
        if (a.counter_version == b.counter_version) {
          return a.code.localeCompare(b.code);
        } else {
          // reversed
          return b.counter_version - a.counter_version;
        }
      });
      return reports;
    },
  },
  methods: {
    filesize,
    anyDateToYm,
    ...mapActions({
      showSnackbar: "showSnackbar",
    }),
    toggleExpand(item) {
      const index = this.expandedRows.indexOf(item.pk);
      if (index > -1) {
        this.expandedRows.splice(index, 1);
      } else {
        this.expandedRows.push(item.pk);
      }
    },
    async loadAttempts() {
      if (!this.listUrl) {
        return;
      }
      this.loading = true;
      try {
        let response = await axios.get(this.listUrl);
        this.attempts = response.data.results;
        this.attemptCount = response.data.count;
      } catch (error) {
        this.attempts = [];
        this.showSnackbar({
          content: "Error fetching SUSHI attempt data: " + error,
          color: "error",
        });
      } finally {
        this.loading = false;
      }
    },
    formatDateTime(value) {
      return isoDateTimeFormatSpans(value);
    },
    cleanup() {
      this.attempts = [];
    },
    async loadCounterReports() {
      this.loadingCounterReports = true;
      try {
        let result = await axios.get("/api/counter-report-type/");
        this.counterReports = result.data;
        if (this.credentials) {
          this.counterReports = this.counterReports.filter(
            (e) => e.counter_version == this.credentials.counter_version,
          );
        }
      } catch (error) {
        this.showSnackbar({
          content: "Error loading counter reports: " + error,
        });
      } finally {
        this.loadingCounterReports = false;
      }
    },
  },

  watch: {
    listUrl(a, b) {
      this.loadAttempts();
    },
  },
  mounted() {
    // this will trigger loadAttempts because of the watch on listUrl
    // so there is not need to call this.loadAttempts() here
    this.currentOrderBy = [...this.defaultOrderBy];
    if (!this.counterReportId) {
      this.loadCounterReports();
    }
  },
};
</script>

<style lang="scss">
.pre {
  font-family: Courier, monospace;
  color: #666666;
  white-space: pre-wrap;
}
</style>
