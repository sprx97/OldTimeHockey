const fs = require('fs');

const sharedConfigPath = '/home/jeremy/oth_shared/config.json';
const sharedConfig = JSON.parse(fs.readFileSync(sharedConfigPath, 'utf8'));
const playoffWeeksPath = '/home/jeremy/oth_shared/playoff_weeks.json';
const playoffWeeks = JSON.parse(fs.readFileSync(playoffWeeksPath, 'utf8'));
const enableLogin = sharedConfig.features && sharedConfig.features.enableLogin;
const year = sharedConfig.year;

if (typeof enableLogin !== 'boolean') {
  throw new Error(`Expected features.enableLogin boolean in ${sharedConfigPath}`);
}

if (year === undefined || year === null || year === '') {
  throw new Error(`Expected year in ${sharedConfigPath}`);
}

const playoffWeekCutoffs = playoffWeeks.last_regular_week_by_year;
const validCutoffs = playoffWeekCutoffs
  && typeof playoffWeekCutoffs === 'object'
  && !Array.isArray(playoffWeekCutoffs)
  && Object.keys(playoffWeekCutoffs).length > 0
  && Object.values(playoffWeekCutoffs).every(week => Number.isInteger(week) && week >= 0);

if (!Number.isInteger(playoffWeeks.default_last_regular_week)
  || playoffWeeks.default_last_regular_week < 0
  || !validCutoffs) {
  throw new Error(`Expected playoff week cutoffs in ${playoffWeeksPath}`);
}

process.env.REACT_APP_ENABLE_LOGIN = String(enableLogin);
process.env.REACT_APP_YEAR = String(year);
process.env.REACT_APP_PLAYOFF_WEEK_CONFIG = JSON.stringify(playoffWeeks);
