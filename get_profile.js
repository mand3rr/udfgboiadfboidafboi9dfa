const fs = require('fs');
const SteamCommunity = require('steamcommunity');

const cookieFile = process.argv[2];
const steamid = process.argv[3];

try {
    const cookies = JSON.parse(fs.readFileSync(cookieFile, 'utf8'));
    const community = new SteamCommunity();

    // Формируем строки куки, убирая дубликаты
    let cookieStrings = [];
    const seen = new Set();

    for (const c of cookies) {
        if (!seen.has(c.name)) {
            cookieStrings.push(`${c.name}=${c.value}`);
            seen.add(c.name);
        }
    }

    community.setCookies(cookieStrings);

    community.getSteamUser(steamid, (err, user) => {
        if (err) {
            console.log(JSON.stringify({ success: false, error: err.message }));
        } else {
            console.log(JSON.stringify({
                success: true,
                nick: user.name,
                avatar: user.getAvatarURL('full')
            }));
        }
        process.exit(0);
    });
} catch (e) {
    console.log(JSON.stringify({ success: false, error: e.message }));
    process.exit(1);
}