import { mask } from "../auth/credentials.js";
import { probeCredentials } from "../auth/probe.js";
import { readSuiteLogin } from "../auth/suiteBridge.js";

const SETUP_CMD = "python -m cherrypick.core.auth setup";

async function main(): Promise<number> {
  const action = process.argv[2];

  switch (action) {
    case "set": {
      // Deliberately not a writer: the suite has exactly ONE path for setting
      // broker credentials, and it is the shared onboarding CLI. Two writers
      // is how credential stores drift.
      console.error(
        "The console does not write credentials — there is one path for the\n" +
          `whole suite:\n\n    ${SETUP_CMD}\n\n` +
          "That writes the shared entries every module (and this console) reads.\n" +
          "After rotating, run `credentials probe` here to re-detect scope.",
      );
      return 2;
    }
    case "probe": {
      const login = await readSuiteLogin();
      if (login.kind === "failed") {
        console.error(`Could not read the suite credential: ${login.reason}`);
        return 1;
      }
      if (login.kind === "absent") {
        console.error(`No suite credential found. Set one with: ${SETUP_CMD}`);
        return 1;
      }
      const creds = login.credentials;
      console.log("Validating against the broker…");
      const probe = await probeCredentials(creds);
      if (!probe.ok) {
        console.error(`Validation failed: ${probe.error}`);
        return 1;
      }
      console.log(`OK. Account ${probe.account}, detected scope: ${probe.scope}.`);
      if (probe.scope === "read") {
        console.log(
          "\nWARNING: this refresh token is READ-ONLY — write-oriented functions\n" +
            "(broker dry-run validation of staged tickets) stay disabled. Rotate in\n" +
            `a trade-scoped refresh token via: ${SETUP_CMD}`,
        );
      }
      return 0;
    }
    case "show": {
      const login = await readSuiteLogin();
      if (login.kind === "failed") {
        console.error(`Could not read the suite credential: ${login.reason}`);
        return 1;
      }
      if (login.kind === "absent") {
        console.log(`No suite credential found. Set one with: ${SETUP_CMD}`);
        return 0;
      }
      const creds = login.credentials;
      console.log("source: suite entries (cherrypick-broker, production:*)");
      console.log(`client secret: ${mask(creds.clientSecret)}`);
      console.log(`refresh token: ${mask(creds.refreshToken)}`);
      return 0;
    }
    default:
      console.error("usage: credentials-cli <show|probe>  (set is handled suite-wide — see `set` for the pointer)");
      return 2;
  }
}

process.exit(await main());
