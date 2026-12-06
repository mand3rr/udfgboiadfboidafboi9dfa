const { LoginSession, EAuthTokenPlatformType } = require('steam-session');

async function main() {
    const token = process.argv[2];
    if (!token) {
        console.error("No token");
        process.exit(1);
    }

    const session = new LoginSession(EAuthTokenPlatformType.WebBrowser);
    session.refreshToken = token;

    try {
        const cookies = await session.getWebCookies();
        console.log(JSON.stringify(cookies));
    } catch (err) {
        console.error(err.message);
        process.exit(1);
    }
}

main();