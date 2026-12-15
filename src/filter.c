#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>
#include <unistd.h>

#include <libavformat/avformat.h>
#include <libavutil/error.h>

#if LIBAVFORMAT_VERSION_MAJOR != 60
#error "The scanner filter requires libavformat 60 headers"
#endif

static const char scanner_path[] = "/usr/lib/plexmediaserver/Plex Media Scanner.original";
static const char default_root_pairs[] = "/media=/media";

static int scanner_analysis(void)
{
    const char *enabled = getenv("PSF_ANALYZE");
    if (!enabled || strcmp(enabled, "1") != 0) {
        return 0;
    }

    char executable[sizeof(scanner_path)];
    ssize_t length = readlink("/proc/self/exe", executable, sizeof(executable));
    if (length != (ssize_t)(sizeof(scanner_path) - 1)) {
        return 0;
    }
    return memcmp(executable, scanner_path, (size_t)length) == 0;
}

static int clean_absolute_path(const char *path, size_t length)
{
    if (length < 2 || path[0] != '/') {
        return 0;
    }

    const char *end = path + length;
    const char *component = path + 1;
    for (;;) {
        const char *slash = memchr(component, '/', (size_t)(end - component));
        size_t size = (size_t)((slash ? slash : end) - component);
        if (size == 0 || (size == 1 && component[0] == '.') ||
            (size == 2 && component[0] == '.' && component[1] == '.')) {
            return 0;
        }
        if (!slash) {
            return 1;
        }
        component = slash + 1;
    }
}

static int below_root(const char *path, const char *root, size_t length)
{
    return strncmp(path, root, length) == 0 && path[length] == '/';
}

static int matches_root_pair(const char *input, const char *resolved)
{
    const char *pair = getenv("PSF_ROOT_PAIRS");
    if (!pair) {
        pair = default_root_pairs;
    }

    // Validate the entire setting even if an earlier pair matched.
    int matched = 0;
    for (;;) {
        const char *end = strchr(pair, ';');
        if (!end) {
            end = pair + strlen(pair);
        }
        const char *separator = memchr(pair, '=', (size_t)(end - pair));
        if (!separator) {
            return 0;
        }
        const char *target = separator + 1;
        size_t source_length = (size_t)(separator - pair);
        size_t target_length = (size_t)(end - target);
        if (memchr(target, '=', target_length) || !clean_absolute_path(pair, source_length) ||
            !clean_absolute_path(target, target_length)) {
            return 0;
        }
        matched |= below_root(input, pair, source_length) && below_root(resolved, target, target_length);
        if (*end == '\0') {
            return matched;
        }
        pair = end + 1;
    }
}

static int eligible_media(const AVFormatContext *context)
{
    if (!context->url || !clean_absolute_path(context->url, strlen(context->url)) ||
        !context->iformat || !context->iformat->name) {
        return 0;
    }

    char resolved[PATH_MAX];
    if (!realpath(context->url, resolved) || !matches_root_pair(context->url, resolved)) {
        return 0;
    }

    const char *extension = strrchr(resolved, '.');
    if (!extension) {
        return 0;
    }
    const char *format = context->iformat->name;
    int matroska = strcmp(format, "matroska,webm") == 0 &&
                  (strcasecmp(extension, ".mkv") == 0 || strcasecmp(extension, ".webm") == 0);
    int mp4 = strcmp(format, "mov,mp4,m4a,3gp,3g2,mj2") == 0 &&
              (strcasecmp(extension, ".mp4") == 0 || strcasecmp(extension, ".mkv") == 0);
    if (!matroska && !mp4) {
        return 0;
    }

    struct stat status;
    return stat(resolved, &status) == 0 && S_ISREG(status.st_mode);
}

int avformat_find_stream_info(AVFormatContext *context, AVDictionary **options)
{
    int (*discover)(AVFormatContext *, AVDictionary **) =
        dlsym(RTLD_NEXT, "avformat_find_stream_info");
    if (!discover) {
        return AVERROR(ENOSYS);
    }

    int result = discover(context, options);
    if (result < 0 || !scanner_analysis() || !eligible_media(context)) {
        return result;
    }

    unsigned int hidden = 0;
    for (unsigned int slot = 0; slot < context->nb_streams; slot++) {
        AVCodecParameters *parameters = context->streams[slot]->codecpar;
        if (parameters->codec_type == AVMEDIA_TYPE_SUBTITLE) {
            // Preserve absolute stream indices and every field except the media type.
            parameters->codec_type = AVMEDIA_TYPE_DATA;
            hidden++;
        }
    }
    if (hidden) {
        dprintf(STDERR_FILENO, "plex-subtitle-filter embedded_subtitles_hidden=%u\n", hidden);
    }
    return result;
}
