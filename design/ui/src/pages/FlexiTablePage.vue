<i18n src="@/locales/common.yaml" lang="yaml"></i18n>

<i18n lang="yaml"></i18n>

<template>
  <v-container fluid class="pa-0">
    <v-row>
      <v-col cols="12">
        <FlexiTableEditor
          :report-id="reportId"
          :key="resetKey"
          @reset-editor="resetEditor"
        ></FlexiTableEditor>
      </v-col>
    </v-row>
  </v-container>
</template>

<script>
import FlexiTableEditor from "@/components/reporting/FlexiTableEditor";
export default {
  name: "FlexiTablePage",

  components: {
    FlexiTableEditor,
  },

  props: {
    reportId: { required: false, type: Number },
  },

  data() {
    return {
      resetKey: 0,
    };
  },

  methods: {
    async resetEditor() {
      await this.$router.replace({ query: {} }).catch(() => {});
      this.$nextTick(() => {
        this.resetKey++;
      });
    },
  },

  watch: {
    reportId() {
      this.resetKey++;
    },
    "$route.query._t": {
      immediate: false,
      handler(newVal) {
        if (newVal && !this.reportId) {
          this.$router
            .replace({ name: "flexitable", query: {} })
            .catch(() => {});
          this.resetKey++;
        }
      },
    },
  },
};
</script>

<style scoped></style>
