<i18n lang="yaml">
en:
  note: |
    The data above were retrieved on-demand from the {openalex} database using the article DOI.
    The data is not stored in CELUS.
  loading: Loading OpenAlex data...
  not_found: No OpenAlex record found for this DOI.
  error: Could not load OpenAlex data.
  open_access_status: OA status
  type: Type
  year: Publication year
  language: Language
  cited_by_count: Cited by
  license: License
  full_text: Full text
  topics: Topics
  affiliations: Affiliations
  funders: Funders
  citations_by_year: Citations by year
  no_doi: No DOI available for this item.
  open_alex_link: OpenAlex link
cs:
  note: |
    Výše zobrazená data byla získána na vyžádání z databáze {openalex} na základě DOI článku.
    Data nejsou uložena v CELUSu.
  loading: Načítám data z OpenAlex...
  not_found: Pro toto DOI nebylo v OpenAlex nalezeno žádné záznamy.
  error: Data z OpenAlex se nepodařilo načíst.
  open_access_status: Stav OA
  type: Typ
  year: Rok publikování
  language: Jazyk
  cited_by_count: Citováno
  license: Licence
  full_text: Plný text
  topics: Témata
  affiliations: Pracoviště
  funders: Financováno
  citations_by_year: Citace podle roku
  no_doi: Tato položka nemá DOI.
  open_alex_link: Odkaz na OpenAlex
</i18n>

<template>
  <v-container fluid class="px-0">
    <div v-if="!doi" class="text-body-2 text-medium-emphasis mt-4">
      {{ $t("no_doi") }}
    </div>

    <div v-else-if="loading" class="d-flex align-center mt-4">
      <v-progress-circular
        indeterminate
        size="24"
        class="mr-3"
      ></v-progress-circular>
      <span class="text-body-2">{{ $t("loading") }}</span>
    </div>

    <v-alert v-else-if="notFound" type="info" variant="tonal" class="mt-4">
      {{ $t("not_found") }}
    </v-alert>

    <v-alert v-else-if="error" type="error" variant="tonal" class="mt-4">
      {{ $t("error") }}
    </v-alert>

    <template v-else-if="data">
      <v-row class="mt-2">
        <!-- Metadata card -->
        <v-col cols="auto">
          <table class="overview-card elevation-2">
            <tr v-if="data">
              <th>{{ $t("open_alex_link") }}</th>
              <td>
                <a :href="data.id" target="_blank" rel="noopener noreferrer">
                  {{ data.id }}
                </a>
              </td>
            </tr>
            <tr v-if="data.type">
              <th>{{ $t("type") }}</th>
              <td>{{ data.type }}</td>
            </tr>
            <tr v-if="data.publication_year">
              <th>{{ $t("year") }}</th>
              <td>{{ data.publication_year }}</td>
            </tr>
            <tr v-if="data.language">
              <th>{{ $t("language") }}</th>
              <td>{{ data.language }}</td>
            </tr>
            <tr v-if="data.open_access">
              <th>{{ $t("open_access_status") }}</th>
              <td>{{ data.open_access.oa_status || "unknown" }}</td>
            </tr>
            <tr v-if="license">
              <th>{{ $t("license") }}</th>
              <td>
                <a
                  v-if="licenseUrl"
                  :href="licenseUrl"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  {{ license
                  }}<v-icon size="x-small" class="ps-1"
                    >fas fa-external-link-alt</v-icon
                  >
                </a>
                <span v-else>{{ license }}</span>
              </td>
            </tr>
            <tr v-if="oaUrl">
              <th>
                {{ $t("full_text") }}
              </th>
              <td>
                <a :href="oaUrl" target="_blank" rel="noopener noreferrer">
                  <ShortenText :text="oaUrl" :length="40" />
                  <v-icon size="x-small" class="ps-1 mt-n1"
                    >fas fa-external-link-alt</v-icon
                  >
                </a>
              </td>
            </tr>
            <tr v-if="data.cited_by_count !== undefined">
              <th>{{ $t("cited_by_count") }}</th>
              <td>{{ formatInteger(data.cited_by_count) }}</td>
            </tr>
          </table>
        </v-col>

        <!-- Citations by year chart -->
        <v-col v-if="citationsByYear.length > 0" cols="auto">
          <h4 class="text-subtitle-2 mb-1 text-center">
            {{ $t("citations_by_year") }}
          </h4>
          <div style="width: 400px; height: 240px">
            <v-chart :option="chartOption" autoresize></v-chart>
          </div>
        </v-col>
      </v-row>

      <!-- Topics -->
      <v-row class="mt-2" v-if="topics.length > 0">
        <v-col>
          <h4 class="text-subtitle-2 mb-2">{{ $t("topics") }}</h4>
          <a
            v-for="topic in topics"
            :key="topic.id"
            :href="topic.id"
            target="_blank"
            rel="noopener noreferrer"
            class="topic-link mr-1 mb-1"
          >
            <v-chip variant="tonal" color="primary">
              {{ topic.display_name
              }}<v-icon size="x-small" class="ps-1 pe-3 mt-n1"
                >fas fa-external-link-alt</v-icon
              >
            </v-chip>
          </a>
        </v-col>
      </v-row>

      <!-- Affiliations -->
      <v-row class="mt-2" v-if="affiliations.length > 0">
        <v-col>
          <h4 class="text-subtitle-2 mb-2">{{ $t("affiliations") }}</h4>
          <ul class="no-bullets">
            <li
              v-for="inst in affiliations"
              :key="inst.id"
              class="text-body-2 mb-1"
            >
              <a :href="inst.id" target="_blank" rel="noopener noreferrer">
                {{ inst.display_name
                }}<v-icon size="x-small" class="ps-1 mt-n1"
                  >fas fa-external-link-alt</v-icon
                >
              </a>
            </li>
          </ul>
        </v-col>
      </v-row>

      <!-- Funders -->
      <v-row class="mt-2" v-if="funders.length > 0">
        <v-col>
          <h4 class="text-subtitle-2 mb-2">{{ $t("funders") }}</h4>
          <ul class="no-bullets">
            <li
              v-for="funder in funders"
              :key="funder.id"
              class="text-body-2 mb-1"
            >
              <a :href="funder.id" target="_blank" rel="noopener noreferrer">
                {{ funder.display_name
                }}<v-icon size="x-small" class="ps-1 mt-n1"
                  >fas fa-external-link-alt</v-icon
                >
              </a>
            </li>
          </ul>
        </v-col>
      </v-row>
    </template>

    <div v-if="data" class="mt-12 border-t-thin pt-3 font-weight-light">
      <v-icon size="x-small" class="mx-1 mt-n1" color="grey"
        >fas fa-info-circle</v-icon
      >
      <i18n-t keypath="note" tag="span">
        <template #openalex>
          <a
            href="https://openalex.org"
            target="_blank"
            rel="noopener noreferrer"
            class="pe-2"
            >OpenAlex<v-icon size="x-small" class="ps-1 mt-n1"
              >fas fa-external-link-alt</v-icon
            ></a
          >
        </template>
      </i18n-t>
    </div>
  </v-container>
</template>

<script>
/* vue-echarts */
import { BarChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import { use } from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import VChart from "vue-echarts";

use([CanvasRenderer, BarChart, GridComponent, TooltipComponent]);
/* ~vue-echarts */

import ShortenText from "@/components/ShortenText.vue";
import { DEFAULT_VCHARTS_COLORS } from "@/libs/charts";
import { formatInteger } from "@/libs/numbers";
import cancellation from "@/mixins/cancellation";

export default {
  name: "OpenAlexInfo",

  components: { VChart, ShortenText },

  mixins: [cancellation],

  props: {
    doi: { type: String, default: "" },
  },

  data() {
    return {
      data: null,
      loading: false,
      error: false,
      notFound: false,
    };
  },

  computed: {
    license() {
      return this.data?.primary_location?.license || "";
    },

    licenseUrl() {
      return this.data?.primary_location?.license_id || null;
    },

    oaUrl() {
      return this.data?.open_access?.oa_url || null;
    },

    topics() {
      return this.data?.topics ? this.data.topics.slice(0, 8) : [];
    },

    affiliations() {
      if (!this.data?.authorships) return [];
      const seen = new Set();
      const result = [];
      for (const authorship of this.data.authorships) {
        for (const inst of authorship.institutions || []) {
          if (inst.id && !seen.has(inst.id)) {
            seen.add(inst.id);
            result.push(inst);
          }
        }
      }
      return result;
    },

    funders() {
      return this.data?.funders || [];
    },

    citationsByYear() {
      if (!this.data?.counts_by_year?.length) return [];
      return [...this.data.counts_by_year].sort((a, b) => a.year - b.year);
    },

    chartOption() {
      const years = this.citationsByYear.map((d) => String(d.year));
      const counts = this.citationsByYear.map((d) => d.cited_by_count);
      return {
        grid: { top: 10, right: 10, bottom: 50, left: 10, containLabel: true },
        xAxis: {
          type: "category",
          data: years,
          axisLabel: { rotate: 45, fontSize: 11 },
        },
        yAxis: {
          type: "value",
          minInterval: 1,
          axisLabel: { fontSize: 11 },
        },
        series: [
          {
            type: "bar",
            data: counts,
            itemStyle: { color: DEFAULT_VCHARTS_COLORS[3] },
          },
        ],
        tooltip: {
          trigger: "axis",
          axisPointer: { type: "shadow" },
          formatter: (params) => `${params[0].axisValue}: ${params[0].value}`,
        },
      };
    },
  },

  methods: {
    formatInteger,

    async fetchData() {
      if (!this.doi) return;
      this.loading = true;
      this.error = false;
      this.notFound = false;
      this.data = null;
      try {
        const result = await this.http({
          url: `/api/openalex/doi/?doi=${encodeURIComponent(this.doi)}`,
          dontShowError: true,
        });
        if (!result.error) {
          this.data = result.response.data;
        } else if (result.response && result.response.status === 404) {
          this.notFound = true;
        } else {
          this.error = true;
        }
      } finally {
        this.loading = false;
      }
    },
  },

  mounted() {
    this.fetchData();
  },

  watch: {
    doi() {
      this.fetchData();
    },
  },
};
</script>

<style scoped lang="scss">
.topic-link {
  display: inline-block;
  text-decoration: none;
}
</style>
