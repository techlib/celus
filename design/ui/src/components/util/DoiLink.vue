<template>
  <a
    :href="`https://doi.org/${doi}`"
    target="_blank"
    rel="noopener noreferrer"
    :class="small ? 'caption' : ''"
  >
    {{ doi }}
    <v-icon class="ps-1 rel-small mb-1">fas fa-external-link-alt</v-icon>
  </a>
</template>

<script>
export default {
  name: "DoiLink",

  props: {
    doi: { type: String, required: true },
    small: { type: Boolean, default: false },
  },
};
</script>

<style scoped lang="scss">
.rel-small {
  font-size: 0.8em;
}
</style>
