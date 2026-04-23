<i18n lang="yaml">
en:
  heatmap: Interest heatmap
cs:
  heatmap: Heatmapa zájmu
</i18n>

<template>
  <v-row>
    <v-col :cols="12">
      <keep-alive>
        <OrganizationPlatformInterestHeatmap>
          <h2>{{ $t("heatmap") }}</h2>
        </OrganizationPlatformInterestHeatmap>
      </keep-alive>
    </v-col>
  </v-row>
</template>

<script>
import OrganizationPlatformInterestHeatmap from "@/components/OrganizationPlatformInterestHeatmap";
export default {
  name: "OrganizationPlatformInterestOverviewPage",
  components: {
    OrganizationPlatformInterestHeatmap,
  },
};
</script>

<style scoped></style>
