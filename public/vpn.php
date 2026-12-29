<?php

declare(strict_types=1);

ini_set('display_errors', '0');
require_once __DIR__ . '/bootstrap.php';

function vpnError(int $status): void
{
    http_response_code($status);
    header('Content-Type: application/xml; charset=UTF-8');
    echo '<error>VPN unavailable</error>';
    exit;
}

// All relative names are fixed or derived from the validated MAC.
function vpnRead(string $base, string $name, int $error = 503): string
{
    $path = "$base/$name";
    if (realpath($path) !== $path || !is_file($path)) {
        vpnError($error);
    }
    $bytes = file_get_contents($path, false, null, 0, 262145);
    if ($bytes === false || $bytes === '' || strlen($bytes) > 262144) {
        vpnError(503);
    }
    return $bytes;
}

function vpnCredentials(string $base, string $mac): string
{
    $file = "$base/vpn-users.json";
    if (file_exists($file) || is_link($file)) {
        $users = json_decode(vpnRead($base, 'vpn-users.json'), false, 8);
        if (!is_object($users)) {
            vpnError(503);
        }
        $seen = [];
        $match = null;
        foreach ($users as $address => $entry) {
            $id = strtoupper(str_replace([':', '-'], '', (string) $address));
            if (!preg_match('/\A[0-9A-F]{12}\z/', $id) || isset($seen[$id]) || !is_object($entry)
                || array_diff(array_keys((array) $entry), ['name', 'username', 'password', 'enabled'])
                || (property_exists($entry, 'enabled') && !is_bool($entry->enabled))) {
                vpnError(503);
            }
            $seen[$id] = true;
            foreach (['name', 'username', 'password'] as $field) {
                if (!is_string($entry->$field ?? null) || !preg_match('/\A[^\r\n\x00]+\z/', $entry->$field)) {
                    vpnError(503);
                }
            }
            if ($id === $mac) {
                $match = $entry;
            }
        }
        if ($match !== null) {
            if (!($match->enabled ?? true)) {
                vpnError(404);
            }
            return $match->username . "\n" . $match->password . "\n";
        }
    }
    return vpnRead($base, "pass/$mac.txt", 404);
}

function vpnFiles(string $base, string $mac): array
{
    $pass = vpnCredentials($base, $mac);
    if (!preg_match('/\A[^\r\n\x00]+\r?\n[^\r\n\x00]+(?:\r?\n)?\z/', $pass)) {
        vpnError(503);
    }
    $prefix = '';
    if (file_exists("$base/clients/$mac") || is_link("$base/clients/$mac")) {
        $prefix = "clients/$mac/";
    }
    return [
        'vpn.cnf' => vpnRead($base, 'vpn.cnf'),
        'ca.crt' => vpnRead($base, 'ca.crt'),
        'client.crt' => vpnRead($base, $prefix . 'client.crt'),
        'client.key' => vpnRead($base, $prefix . 'client.key'),
        'ta.key' => vpnRead($base, 'ta.key'),
        'pass.txt' => $pass,
    ];
}

// POSIX ustar, fixed ASCII names and metadata. No temporary files.
function vpnTar(array $files): string
{
    $tar = '';
    foreach ($files as $name => $data) {
        $size = strlen($data);
        $header = str_pad($name, 100, "\0")
            . sprintf("%07o\0%07o\0%07o\0%011o\0%011o\0", 0600, 0, 0, $size, 0)
            . "        0" . str_repeat("\0", 100) . "ustar\00000";
        $header = str_pad($header, 512, "\0");
        $sum = array_sum(unpack('C*', $header));
        $tar .= substr_replace($header, sprintf("%06o\0 ", $sum), 148, 8)
            . $data . str_repeat("\0", (512 - $size % 512) % 512);
    }
    return $tar . str_repeat("\0", 1024);
}

// Shared by all devices, kept outside the web root and the Git sync.
function vpnSigningKey(string $state): string
{
    $path = "$state/.signing-key";
    if (is_link($path)) {
        vpnError(503);
    }
    $file = fopen($path, 'c+b');
    if (!$file || !flock($file, LOCK_EX)) {
        vpnError(503);
    }
    $key = fread($file, 33);
    if ($key === '') {
        $key = random_bytes(32);
        if (fwrite($file, $key) !== 32 || !fflush($file)) {
            vpnError(503);
        }
    }
    fclose($file);
    if ($key === false || strlen($key) !== 32) {
        vpnError(503);
    }
    return $key;
}

function vpnServe(bool $download): void
{
    $force = !$download && ($_GET['force'] ?? null) === '1';
    $available = strcasecmp(trim($_SERVER['HTTP_X_SNOM_VPN'] ?? ''), 'available') === 0;
    $device = '-';
    $result = 'failed';
    // Also cover early exits and disconnects without logging raw request data.
    register_shutdown_function(static function () use ($download, $force, $available, &$device, &$result) {
        if (connection_aborted()) {
            $result = 'aborted';
        }
        error_log(sprintf(
            'snom-vpn endpoint=%s device=%s status=%d available=%d force=%d result=%s',
            $download ? 'download' : 'settings', $device, http_response_code(), $available, $force, $result
        ));
    });

    header('Cache-Control: no-store, private');
    header('X-Content-Type-Options: nosniff');
    if (!in_array($_SERVER['HTTPS'] ?? '', ['on', '1'], true)) {
        vpnError(403);
    }
    if ($_SERVER['REQUEST_METHOD'] !== 'GET') {
        header('Allow: GET');
        vpnError(405);
    }
    $token = $_GET['token'] ?? null;
    $proof = null;
    if ($download && is_string($token) && str_contains($token, '.')) {
        [$token, $proof] = explode('.', $token, 2);
    }
    $mac = is_string($token) ? strtoupper(str_replace([':', '-'], '', $token)) : '';
    if (!preg_match('/\A[0-9A-F]{12}\z/', $mac)) {
        vpnError(400);
    }
    $device = substr(hash('sha256', $mac), 0, 16);
    snomMaintenanceGuard('vpn');
    clearstatcache(true);
    $base = dirname(__DIR__) . '/config/vpn';
    if (realpath($base) !== $base) {
        vpnError(503);
    }
    $files = vpnFiles($base, $mac);
    $tar = vpnTar($files);
    $version = hash('sha256', $tar);
    $state = "$base/state";
    if (realpath($state) !== $state) {
        vpnError(503);
    }
    umask(0077);
    $query = "token=$mac&v=$version";
    $signature = hash_hmac('sha256', "/vpn-download.php?$query", vpnSigningKey($state));
    if ($download) {
        // Accept previously issued signed links during the transition.
        if ($proof === null && ($_GET['v'] ?? null) === $version) {
            $proof = $_GET['sig'] ?? null;
        }
        if (!is_string($proof) || !hash_equals($signature, $proof)) {
            vpnError(403);
        }
    } else {
        header('Content-Type: application/xml; charset=UTF-8');
        $xml = new DOMDocument('1.0', 'UTF-8');
        $root = $xml->appendChild($xml->createElement('phone-settings'));
        $settings = ['vpn_on' => 'on'];
        // A previous HTTP transfer does not prove the phone retained its files.
        $settings['vpn_tarball_url'] = "https://snom.dataklo.de/vpn-download.php?token=$mac.$signature";
        foreach ($settings as $key => $value) {
            $node = $root->appendChild($xml->createElement($key));
            $node->setAttribute('perm', $key === 'vpn_tarball_url' ? 'RW' : 'R');
            $node->appendChild($xml->createTextNode($value));
        }
        echo $xml->saveXML();
        $result = 'url_offered';
        return;
    }

    header('Content-Type: application/x-tar');
    header('Content-Disposition: attachment; filename="vpnclient-' . $mac . '.tar"');
    header('Content-Length: ' . strlen($tar));
    echo $tar;
    if (ob_get_level() > 0) {
        ob_flush();
    }
    flush();
    // Best effort only. HTTP delivery cannot confirm installation on the phone.
    if (connection_status() === CONNECTION_NORMAL) {
        $result = 'tar_sent';
    }
}
