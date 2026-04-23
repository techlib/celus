<template>
  <v-row>
    <v-col>
      <StoredReportsTable></StoredReportsTable>
    </v-col>
  </v-row>
</template>

<script>
import StoredReportsTable from "@/components/reporting/StoredReportsTable";
export default {
  name: "FlexibleReportsPage",
  components: { StoredReportsTable },
};
</script>

<style scoped></style>
