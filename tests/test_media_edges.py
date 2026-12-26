import unittest
from unittest.mock import patch
from pathlib import Path
from yt_dlp.extractor.bilibili import BiliBiliIE

import transcriber as t
from exports import cleanup_history, export_transcript

SRT = '1\n00:00:01,000 --> 00:00:02,000\n完整字幕\n'


class MediaTests(unittest.TestCase):
    def test_muxed_only_video_still_returns_subtitles(self):
        data = dict(id='sample', title='课程', formats=[
            dict(url='https://example.org/demo.mp4', acodec='mp4a', vcodec='avc1')],
            subtitles={'zh': [dict(ext='srt', data=SRT)]})
        with patch.object(BiliBiliIE, '_real_extract', return_value=data), patch.object(
                t, '_download_audio') as download:
            final = list(t.transcribe_video('BV1GJ411x7h7'))[-1]
            self.assertEqual(final.result.text, '完整字幕')
            download.assert_not_called()

    def test_muxed_only_audio_path_stops_before_download(self):
        with self.assertRaisesRegex(t.TranscriptionError, '独立音轨'):
            t._download_audio({'formats': [{'vcodec': 'avc1', 'acodec': 'mp4a'}]}, Path('.'))

    def test_bad_primary_tracks_fall_back(self):
        for bad in ['[]', 'null', '{"body":[null]}', '{"events":[{"segs":[null]}]}',
                    '{"body":[{"from":0,"to":1,"content":null}]}']:
            with self.subTest(bad=bad):
                result = t._extract_subtitle({'subtitles': {
                    'zh': [None, {'ext': None}, dict(ext='json', data=bad)],
                    'en': [dict(ext='srt', data=SRT)]}})
                self.assertEqual(result[0][0].text, '完整字幕')
                self.assertIn('en', result[1])

    def test_asr_all_or_nothing(self):
        first = dict(text='甲。', sentence_info=[dict(start=0, end=500, text='甲')])
        for times in [None, [None], [dict(start=0, end=500, text='乙')],
                      [dict(start=500, end=600, text='丙')]]:
            with self.subTest(times=times), patch.object(t, '_get_model') as model:
                model.return_value.generate.return_value = [first, dict(text='乙', sentence_info=times)]
                text, cues = t._asr_transcribe(Path('unused.wav'))
                self.assertEqual((text, cues), ('甲。\n\n乙', ()))
                record = export_transcript(t.Transcript('课程', 'test', text, 'ASR', cues))
                self.addCleanup(cleanup_history, [record])
                self.assertEqual([Path(f).suffix for f in record['files']], ['.txt', '.md'])
                self.assertIn(text, Path(record['files'][0]).read_text(encoding='utf-8'))

    def test_complete_timing_kept(self):
        with patch.object(t, '_get_model') as model:
            model.return_value.generate.return_value = [
                dict(text='甲。', sentence_info=[dict(start=0, end=500, text='甲')]),
                dict(text='乙', sentence_info=[dict(start=500, end=1000, text='乙')])]
            self.assertEqual(len(t._asr_transcribe(Path('unused.wav'))[1]), 2)

    def test_blank_page_is_not_silently_dropped(self):
        with self.assertRaises(t.TranscriptionError):
            t.normalize_video_url('https://www.bilibili.com/video/BV1GJ411x7h7?p=')
