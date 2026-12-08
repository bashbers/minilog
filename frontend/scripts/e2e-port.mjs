export function getE2EPort() {
  const value = process.env.E2E_PORT;
  if (value === undefined) return 4173;

  if (!/^[0-9]+$/.test(value)) {
    throw new Error(`Invalid E2E_PORT=${JSON.stringify(value)}; set it to a decimal TCP port from 1 to 65535, or unset it to use 4173.`);
  }

  const port = Number(value);
  if (!Number.isSafeInteger(port) || port < 1 || port > 65535) {
    throw new Error(`Invalid E2E_PORT=${JSON.stringify(value)}; set it to a decimal TCP port from 1 to 65535, or unset it to use 4173.`);
  }

  return port;
}

try {
  getE2EPort();
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
