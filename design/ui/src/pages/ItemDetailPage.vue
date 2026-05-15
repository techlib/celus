<i18n lang="yaml" src="@/locales/charts.yaml"></i18n>

<i18n lang="yaml" src="@/locales/common.yaml"></i18n>

<i18n lang="yaml">
en:
  available_from_platforms: Available from platforms
  this_item_on_platform: Link to this item on the selected platform
  this_item_no_platform: Link to all data for this item without platform filter
  current_platform: Current platform
  no_platform: Regardless of platform
  not_available_from_any_platform: This item did not appear on any platform in the selected time period.
  try_larger_window: Try selecting a broader date range.
  tab_charts: Charts
  tab_openalex: OpenAlex
cs:
  available_from_platforms: Dostupné na platformách
  this_item_on_platform: Odkaz na tuto jednotku na uvedené platformě
  this_item_no_platform: Odkaz na souhrná data pro tuto jednotku bez ohledu na platformu
  current_platform: Právě zobrazovaná platforma
  no_platform: Bez ohledu na platformu
  not_available_from_any_platform: Tato jednotka se v zvoleném časovém období neobjevila na žádné platformě.
  try_larger_window: Zkuste vybrat širší časové období.
  tab_charts: Grafy
  tab_openalex: OpenAlex
</i18n>

<template>
  <v-container fluid class="ml-0 px-2 px-sm-2">
    <v-row no-gutters>
      <v-col>
        <v-breadcrumbs :items="breadcrumbs" class="pl-0">
          <template v-slot:item="props">
            <router-link
              v-if="props.item.linkName"
              :to="{ name: props.item.linkName, params: props.item.linkParams }"
            >
              {{ props.item.text }}
            </router-link>
            <span v-else>
              <ShortenText :text="props.item.text"></ShortenText>
            </span>
          </template>
        </v-breadcrumbs>
      </v-col>
    </v-row>
    <v-row>
      <v-col cols="auto">
        <table class="overview-card elevation-2">
          <tr v-if="this.platformId">
            <th>{{ $t("platform") }}</th>
            <td>{{ platformName }}</td>
          </tr>
          <tr v-if="this.titleId">
            <th>{{ $t("title") }}</th>
            <td>{{ titleName }}</td>
          </tr>
          <tr>
            <th>{{ $t("labels.item") }}</th>
            <td class="font-weight-medium">{{ itemName }}</td>
          </tr>
          <tr v-if="item">
            <th>{{ $t("labels.authors") }}</th>
            <td>
              <ul class="no-bullets fixed-height">
                <span
                  v-for="(author, index) in item.authors"
                  :key="index"
                  class="font-italic"
                  >{{ index > 0 ? ", " : "" }}{{ author.name }}</span
                >
              </ul>
            </td>
          </tr>
          <tr v-if="item">
            <th>{{ $t("title_fields.doi") }}</th>
            <td>
              <DoiLink v-if="item.doi" :doi="item.doi"></DoiLink>
            </td>
          </tr>
          <template v-if="title">
            <tr v-for="(prop, index) in ['isbn', 'issn', 'eissn']" :key="index">
              <th>{{ $t("title_fields." + prop) }}</th>
              <td>{{ title[prop] }}</td>
            </tr>
          </template>
          <template v-else-if="item">
            <tr v-for="(prop, index) in ['isbn', 'issn', 'eissn']" :key="index">
              <th>{{ $t("title_fields." + prop) }}</th>
              <td>
                <router-link
                  :to="{
                    name: 'title-list',
                    query: {
                      search: item[prop],
                    },
                  }"
                  >{{ item[prop] }}</router-link
                >
              </td>
            </tr>
          </template>
          <tr v-if="item">
            <th>{{ $t("labels.publication_date") }}</th>
            <td>{{ item.publication_date ?? "" }}</td>
          </tr>
          <tr v-if="item">
            <th>
              <v-tooltip max-width="600px" location="bottom">
                <template #activator="{ props }">
                  <span v-bind="props">
                    {{ $t("title_fields.proprietary_ids") }}
                    <v-icon color="info" size="small">fa-info-circle</v-icon>
                  </span>
                </template>
                <span v-text="$t('title_fields.proprietary_ids_tt')"></span>
              </v-tooltip>
            </th>
            <td>
              <ul
                class="no-bullets fixed-height"
                :class="item.proprietary_ids.length > 4 ? 'text-caption' : ''"
              >
                <li v-for="(pid, index) in item.proprietary_ids" :key="index">
                  {{ pid }}
                </li>
              </ul>
            </td>
          </tr>
        </table>
      </v-col>
      <v-col cols="auto" v-if="item">
        <table class="overview-card elevation-2">
          <tr class="header">
            <th colspan="2" v-text="$t('interest')"></th>
          </tr>
          <tr v-for="ig in interestGroups" :key="ig.short_name">
            <th
              v-text="ig.name"
              :class="{
                'subdued-th':
                  interestsLoading || interests[ig.short_name] === 0,
              }"
            ></th>
            <td class="text-right">
              <span
                v-if="interestsLoading"
                class="fas fa-spinner fa-spin subdued"
              >
              </span>
              <span v-else :class="{ subdued: interests[ig.short_name] === 0 }">
                {{ formatInteger(interests[ig.short_name]) }}
              </span>
            </td>
          </tr>
        </table>
      </v-col>
      <v-col cols="auto" v-if="item && item.parent_titles.length > 0">
        <table class="overview-card elevation-2">
          <tr class="header">
            <th
              colspan="2"
              v-text="$tc('labels.parent_title', item.parent_titles.length)"
            ></th>
          </tr>
          <tr v-for="t in item.parent_titles" :key="t.pk">
            <td>
              <router-link
                :to="{ name: 'title-detail', params: { titleId: t.pk } }"
                >{{ t.name }}</router-link
              >
            </td>
          </tr>
        </table>
      </v-col>
      <v-col cols="auto" v-if="availableFromPlatforms !== null">
        <table class="overview-card elevation-2">
          <tbody>
            <tr class="header">
              <th colspan="2" v-text="$t('available_from_platforms')"></th>
            </tr>
            <tr v-if="availableFromPlatforms.length === 0">
              <td
                class="text-caption pt-3"
                @mouseenter="changeDateSelectorHighlight({ highlight: true })"
                @mouseleave="changeDateSelectorHighlight({ highlight: false })"
              >
                <div>
                  <v-icon size="x-small" color="warning" class="mb-1"
                    >fa fa-exclamation-triangle</v-icon
                  >
                  {{ $t("not_available_from_any_platform") }}
                </div>
                <div v-if="hasInterestOutsideOfTimeRange">
                  {{ $t("try_larger_window") }}
                </div>
              </td>
            </tr>
            <tr v-for="platform in availableFromPlatforms" :key="platform.pk">
              <td>
                <router-link
                  :to="{
                    name: 'platform-detail',
                    params: { platformId: platform.pk },
                  }"
                >
                  {{ platform.name }}
                </router-link>
              </td>
              <td class="text-right">
                <v-tooltip location="bottom" v-if="platform.pk !== platformId">
                  <template v-slot:activator="{ props }">
                    <v-btn
                      size="small"
                      icon
                      variant="text"
                      v-bind="props"
                      color="secondary"
                      :to="{
                        name: 'platform-item-detail',
                        params: {
                          platformId: platform.pk,
                          itemId: itemId,
                        },
                      }"
                    >
                      <v-icon size="small">fas fa-external-link-alt</v-icon>
                    </v-btn>
                  </template>
                  <span v-text="$t('this_item_on_platform')"></span>
                </v-tooltip>
                <v-tooltip location="bottom" v-else>
                  <template v-slot:activator="{ props }">
                    <span v-bind="props">
                      <v-btn
                        size="small"
                        variant="text"
                        icon
                        color="secondary"
                        disabled
                      >
                        <v-icon size="small">fas fa-arrow-left</v-icon>
                      </v-btn>
                    </span>
                  </template>
                  <span v-text="$t('current_platform')"></span>
                </v-tooltip>
              </td>
            </tr>
            <tr
              v-if="
                platformId &&
                availableFromPlatforms &&
                availableFromPlatforms.length > 1
              "
              class="mt-4"
            >
              <td
                v-text="$t('no_platform')"
                class="pt-4 font-weight-light"
              ></td>
              <td class="text-right pt-4">
                <v-tooltip location="bottom">
                  <template v-slot:activator="{ props }">
                    <v-btn
                      size="small"
                      icon
                      variant="text"
                      v-bind="props"
                      color="secondary"
                      :to="{
                        name: 'item-detail',
                        params: { itemId: itemId },
                      }"
                    >
                      <v-icon size="small">fas fa-external-link-alt</v-icon>
                    </v-btn>
                  </template>
                  <span v-text="$t('this_item_no_platform')"></span>
                </v-tooltip>
              </td>
            </tr>
          </tbody>
        </table>
      </v-col>
    </v-row>
    <v-tabs
      v-model="tab"
      color="#2d5854"
      centered
      bg-color="rgb(45 88 84 / 5%)"
      grow
      class="mt-6"
    >
      <v-tab value="charts">{{ $t("tab_charts") }}</v-tab>
      <v-tab value="openalex">{{ $t("tab_openalex") }}</v-tab>
    </v-tabs>
    <v-tabs-window v-model="tab">
      <v-tabs-window-item value="charts">
        <section>
          <v-container fluid>
            <v-row>
              <v-col>
                <h3>{{ $t("overview") }}</h3>
              </v-col>
            </v-row>
            <v-row>
              <v-col>
                <CounterChartSet
                  :platform-id="platformId"
                  :title-id="titleId"
                  :item-id="itemId"
                  :report-views-url="reportViewsUrl"
                  scope="title"
                >
                </CounterChartSet>
              </v-col>
            </v-row>
          </v-container>
        </section>
      </v-tabs-window-item>
      <v-tabs-window-item value="openalex">
        <v-container fluid>
          <OpenAlexInfo
            v-if="tab === 'openalex'"
            :doi="item ? item.doi : ''"
          ></OpenAlexInfo>
        </v-container>
      </v-tabs-window-item>
    </v-tabs-window>
  </v-container>
</template>

<script>
import CounterChartSet from "@/components/charts/CounterChartSet";
import OpenAlexInfo from "@/components/publications/OpenAlexInfo.vue";
import ShortenText from "@/components/ShortenText.vue";
import DoiLink from "@/components/util/DoiLink.vue";
import { formatInteger } from "@/libs/numbers";
import cancellation from "@/mixins/cancellation";
import { mapActions, mapGetters, mapState } from "vuex";

export default {
  name: "ItemDetailPage",
  components: {
    ShortenText,
    DoiLink,
    CounterChartSet,
    OpenAlexInfo,
  },
  mixins: [cancellation],
  props: {
    platformId: { required: false, type: Number },
    titleId: { required: false, type: Number },
    itemId: { required: true, type: Number },
  },
  data() {
    return {
      item: null,
      title: null,
      interests: {},
      interestsLoading: false,
      platformData: null,
      annotationsCount: 0,
      availableFromPlatforms: null,
      hasInterestOutsideOfTimeRange: false,
      tab: "charts",
    };
  },
  computed: {
    ...mapState({
      interestGroups: (state) => state.interest.interestGroups,
    }),
    ...mapGetters({
      selectedOrganization: "selectedOrganization",
      dateRangeStart: "dateRangeStartText",
      dateRangeEnd: "dateRangeEndText",
    }),
    platform() {
      return this.platformData;
    },
    platformName() {
      if (this.platform) {
        return this.platform.name;
      }
      return "";
    },
    titleName() {
      if (this.title) {
        return this.title.name;
      }
      return "";
    },
    itemName() {
      if (this.item) {
        return this.item.name;
      }
      return "";
    },
    breadcrumbs() {
      if (this.platformId && this.titleId) {
        return [
          {
            text: this.$t("pages.platforms"),
            linkName: "platform-list",
          },
          {
            text: this.platformName,
            linkName: "platform-detail",
            linkParams: {
              platformId: this.platformId,
            },
          },
          {
            text: this.titleName,
            linkName: "platform-title-detail",
            linkParams: {
              platformId: this.platformId,
              titleId: this.titleId,
            },
          },
          {
            text: this.itemName,
          },
        ];
      } else if (this.platformId) {
        return [
          {
            text: this.$t("pages.platforms"),
            linkName: "platform-list",
          },
          {
            text: this.platformName,
            linkName: "platform-detail",
            linkParams: {
              platformId: this.platformId,
            },
          },
          {
            text: this.itemName,
          },
        ];
      } else if (this.titleId) {
        return [
          {
            text: this.$t("titles"),
            linkName: "title-list",
          },
          {
            text: this.titleName,
            linkName: "title-detail",
            linkParams: {
              titleId: this.titleId,
            },
          },
          {
            text: this.itemName,
          },
        ];
      } else {
        return [
          {
            text: this.itemName,
          },
        ];
      }
    },
    itemInterestUrl() {
      if (this.itemInterestUrlNoDates) {
        return `${this.itemInterestUrlNoDates}?start=${this.dateRangeStart}&end=${this.dateRangeEnd}&interest=true&parent_titles=true`;
      }
      return null;
    },
    itemInterestUrlNoDates() {
      if (this.selectedOrganization && this.titleId && this.itemId) {
        if (this.platformId) {
          return `/api/organization/${this.selectedOrganization.pk}/platform/${this.platformId}/title/${this.titleId}/item/${this.itemId}/`;
        } else {
          // this is the case when no platform is specified
          return `/api/organization/${this.selectedOrganization.pk}/title/${this.titleId}/item/${this.itemId}/`;
        }
      } else if (this.selectedOrganization && this.itemId) {
        if (this.platformId) {
          return `/api/organization/${this.selectedOrganization.pk}/platform/${this.platformId}/item/${this.itemId}/`;
        } else {
          return `/api/organization/${this.selectedOrganization.pk}/item/${this.itemId}/`;
        }
      }
      return null;
    },
    titleUrl() {
      if (this.titleId) {
        return `/api/title/${this.titleId}/`;
      }
      return null;
    },
    reportViewsUrl() {
      if (this.itemInterestUrlNoDates) {
        return `${this.itemInterestUrlNoDates}report-views/`;
      }
      return null;
    },
    selectedOrganizationId() {
      return this.selectedOrganization.pk;
    },
  },
  methods: {
    ...mapActions({
      showSnackbar: "showSnackbar",
      changeDateSelectorHighlight: "changeDateSelectorHighlight",
    }),
    formatInteger: formatInteger,
    async loadTitle() {
      if (this.titleUrl) {
        const result = await this.http({ url: this.titleUrl });
        if (!result.error) {
          this.title = result.response.data;
        }
      }
    },
    async loadInterest() {
      if (this.itemInterestUrl) {
        this.interestsLoading = true;
        try {
          const result = await this.http({
            url: this.itemInterestUrl,
            dontShowError: true,
          });
          if (!result.error) {
            this.interests = result.response.data.interests;
            this.item = result.response.data;
          } else {
            this.interests = {};
            this.item = null;
          }
        } finally {
          this.interestsLoading = false;
        }
      }
    },
    async loadPlatform() {
      if (this.selectedOrganization && this.platformId) {
        const result = await this.http({
          url: `/api/organization/${this.selectedOrganization.pk}/platform/${this.platformId}/`,
        });
        if (!result.error) {
          this.platformData = result.response.data;
        }
      }
    },
    async loadAllPlatforms() {
      this.hasInterestOutsideOfTimeRange = false;
      if (this.selectedOrganization && this.itemId) {
        const url = `/api/organization/${this.selectedOrganization.pk}/item/${this.itemId}/platforms/?start=${this.dateRangeStart}&end=${this.dateRangeEnd}`;
        const result = await this.http({
          url,
          dontShowError: true,
        });
        if (!result.error) {
          this.availableFromPlatforms = result.response.data;
          if (
            result.response.data.length === 0 &&
            this.dateRangeStart &&
            this.dateRangeEnd
          ) {
            const resultNoDates = await this.http({
              url: `/api/organization/${this.selectedOrganization.pk}/item/${this.itemId}/platforms/`,
              dontShowError: true,
            });
            if (
              !resultNoDates.error &&
              resultNoDates.response.data.length > 0
            ) {
              this.hasInterestOutsideOfTimeRange = true;
            }
          }
        }
      } else {
        this.availableFromPlatforms = null;
      }
    },
  },
  created() {
    if (this.platformId) {
      this.loadPlatform();
    }
    this.loadTitle();
    this.loadInterest();
    this.loadAllPlatforms();
  },
  watch: {
    selectedOrganizationId() {
      if (this.platformId) {
        this.loadPlatform();
      }
      this.loadTitle();
      this.loadInterest();
      this.loadAllPlatforms();
    },
    itemInterestUrl() {
      this.loadInterest();
      this.loadAllPlatforms();
    },
    platformId() {
      this.loadPlatform();
    },
    titleId() {
      this.loadTitle();
    },
    itemId() {
      this.loadInterest();
      this.loadAllPlatforms();
    },
  },
};
</script>

<style scoped lang="scss">
ul.fixed-height {
  max-height: 6rem;
  overflow-y: auto;
}
</style>
