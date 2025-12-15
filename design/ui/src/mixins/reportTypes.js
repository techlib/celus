import { Dimension } from "@/libs/flexi-reports";
import { localizedNamer } from "@/libs/sorting";
import axios from "axios";

export default {
  data() {
    return {
      allReportTypes: [],
      reportTypeMap: new Map(),
    };
  },

  computed: {
    reportTypesUrl() {
      return `/api/report-type/?nonzero-only`;
    },
    locale() {
      return this.$i18n?.locale || "en";
    },
  },

  methods: {
    async fetchReportTypes() {
      try {
        let resp = await axios.get(this.reportTypesUrl);
        this.allReportTypes = resp.data;
        const namer = localizedNamer(this.locale);
        this.allReportTypes.forEach((rt) => (rt.name = namer(rt)));
        this.allReportTypes = this.allReportTypes.sort((a, b) =>
          a.name.localeCompare(b.name),
        );
        const i18n = this.$i18n || { locale: "en", t: (key) => key };
        this.allReportTypes.forEach((rt) => {
          rt.dimensions_sorted.forEach((dim, idx) => {
            dim.id = `dim${idx + 1}`;
          });
          rt.dimensionObjs = rt.dimensions_sorted.map((dim) => {
            let obj = Dimension.fromObject(dim.id, dim);
            obj.name = obj.getName(i18n);
            return obj;
          });
        });
        let rtMap = new Map();
        this.allReportTypes.forEach((rt) => rtMap.set(rt.pk, rt));
        this.reportTypeMap = rtMap;
      } catch (error) {
        this.showSnackbar({
          content: "Could not report types: " + error,
          color: "error",
        });
      }
    },
  },
};
