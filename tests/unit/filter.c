#include <assert.h>
#include <stdlib.h>
#include <string.h>

#include <libavformat/avformat.h>

static int discovery_result;
static unsigned int discovery_calls;

static int original_discovery(AVFormatContext *context, AVDictionary **options)
{
    (void)options;
    assert(context->streams[1]->codecpar->codec_type == AVMEDIA_TYPE_SUBTITLE);
    discovery_calls++;
    return discovery_result;
}

// The fake library defines this pointer for the harness to initialize.
extern int (*test_discovery)(AVFormatContext *, AVDictionary **);

int main(int argc, char **argv)
{
    assert(argc == 6);
    const AVInputFormat format = {.name = argv[1]};
    const int filter_expected = atoi(argv[4]);
    const char *opt_in = argv[5];
    discovery_result = atoi(argv[3]);

    if (strcmp(opt_in, "unset") == 0) {
        assert(unsetenv("PSF_ANALYZE") == 0);
    } else {
        assert(setenv("PSF_ANALYZE", opt_in, 1) == 0);
    }

    AVCodecParameters video = {.codec_type = AVMEDIA_TYPE_VIDEO, .codec_id = AV_CODEC_ID_H264};
    AVCodecParameters subtitle = {.codec_type = AVMEDIA_TYPE_SUBTITLE, .codec_id = AV_CODEC_ID_ASS};
    AVCodecParameters audio = {.codec_type = AVMEDIA_TYPE_AUDIO, .codec_id = AV_CODEC_ID_AAC};
    AVCodecParameters attachment = {.codec_type = AVMEDIA_TYPE_ATTACHMENT, .codec_id = AV_CODEC_ID_TTF};
    AVCodecParameters second_subtitle = {.codec_type = AVMEDIA_TYPE_SUBTITLE, .codec_id = AV_CODEC_ID_MOV_TEXT};
    AVStream streams[] = {
        {.index = 0, .codecpar = &video},
        {.index = 1, .codecpar = &subtitle},
        {.index = 2, .codecpar = &audio},
        {.index = 3, .codecpar = &attachment},
        {.index = 4, .codecpar = &second_subtitle},
    };
    AVStream *stream_list[] = {&streams[0], &streams[1], &streams[2], &streams[3], &streams[4]};
    AVFormatContext context = {
        .iformat = &format,
        .nb_streams = 5,
        .streams = stream_list,
        .url = argv[2],
    };

    test_discovery = original_discovery;

    assert(avformat_find_stream_info(&context, NULL) == discovery_result);
    assert(discovery_calls == 1);
    assert(context.nb_streams == 5 && context.streams == stream_list);
    for (unsigned int i = 0; i < context.nb_streams; i++) {
        assert(stream_list[i] == &streams[i] && streams[i].index == (int)i);
    }
    assert(streams[0].codecpar == &video && streams[1].codecpar == &subtitle);
    assert(streams[2].codecpar == &audio && streams[3].codecpar == &attachment);
    assert(streams[4].codecpar == &second_subtitle);

    const enum AVMediaType expected_subtitle = filter_expected ? AVMEDIA_TYPE_DATA : AVMEDIA_TYPE_SUBTITLE;
    assert(video.codec_type == AVMEDIA_TYPE_VIDEO && video.codec_id == AV_CODEC_ID_H264);
    assert(audio.codec_type == AVMEDIA_TYPE_AUDIO && audio.codec_id == AV_CODEC_ID_AAC);
    assert(attachment.codec_type == AVMEDIA_TYPE_ATTACHMENT && attachment.codec_id == AV_CODEC_ID_TTF);
    assert(subtitle.codec_type == expected_subtitle && subtitle.codec_id == AV_CODEC_ID_ASS);
    assert(second_subtitle.codec_type == expected_subtitle && second_subtitle.codec_id == AV_CODEC_ID_MOV_TEXT);
    return EXIT_SUCCESS;
}
