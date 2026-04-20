import js from "@eslint/js";
import tsPlugin from "@typescript-eslint/eslint-plugin";
import tsParser from "@typescript-eslint/parser";
import prettier from "eslint-config-prettier";
import pluginVue from "eslint-plugin-vue";
import globals from "globals";
import vueParser from "vue-eslint-parser";

export default [
  {
    ignores: [
      "node_modules/**",
      "dist/**",
      ".yarn/**",
      "public/**",
      "specs/**",
    ],
  },

  js.configs.recommended,
  ...pluginVue.configs["flat/essential"],
  ...pluginVue.configs["flat/base"],

  {
    rules: {
      // Vuetify uses slot modifiers like v-slot:item.name="..."
      "vue/valid-v-slot": ["error", { allowModifiers: true }],
      // Single-word component names are fine for us (View, Dashboard, etc.)
      "vue/multi-word-component-names": "off",
      // Allow unused function args
      "no-unused-vars": [
        "error",
        {
          args: "none",
          caughtErrors: "none",
          varsIgnorePattern: "^_",
          ignoreRestSiblings: true,
        },
      ],
    },
  },

  {
    files: ["**/*.{js,mjs,cjs,vue,ts,tsx}"],
    languageOptions: {
      ecmaVersion: "latest",
      sourceType: "module",
      globals: {
        ...globals.node,
        ...globals.browser,
      },
    },
  },

  {
    // Web workers (classic + shared) have their own globals like `onconnect`,
    // `self`, `postMessage`, etc.
    files: ["**/src/workers/**/*.{js,mjs,ts}"],
    languageOptions: {
      globals: {
        ...globals.worker,
        ...globals.sharedWorker,
      },
    },
  },

  {
    files: ["**/*.vue"],
    languageOptions: {
      parser: vueParser,
      parserOptions: {
        parser: tsParser,
        extraFileExtensions: [".vue"],
        ecmaVersion: "latest",
        sourceType: "module",
      },
    },
  },

  {
    files: ["**/*.{ts,tsx}"],
    languageOptions: {
      parser: tsParser,
      parserOptions: {
        ecmaVersion: "latest",
        sourceType: "module",
      },
    },
    plugins: { "@typescript-eslint": tsPlugin },
    rules: {
      ...tsPlugin.configs.recommended.rules,
    },
  },

  prettier,
];
