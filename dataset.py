"""
Dataset management for evaluation
"""

from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field
import json
import os


@dataclass
class MeetingInput:
    """Input data for meeting evaluation"""
    video_path: Optional[str] = None
    whiteboard_frames: Optional[List[str]] = None
    asr_transcript: str = ""
    generated_minutes: str = ""
    meeting_id: str = ""
    language: str = "auto"  # auto / chinese / english
    metadata: Dict[str, Any] = field(default_factory=dict)


class EvaluationDataset:
    """Dataset for meeting minutes evaluation"""
    
    def __init__(self, data_path: Optional[str] = None):
        self.data_path = data_path
        self.samples: List[MeetingInput] = []
        
        if data_path and os.path.exists(data_path):
            self.load_from_file(data_path)
    
    def add_sample(self, sample: MeetingInput):
        """Add a sample to the dataset"""
        self.samples.append(sample)
    
    def load_from_file(self, file_path: str):
        """Load dataset from JSON file"""
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        for item in data:
            sample = MeetingInput(
                video_path=item.get('video_path'),
                whiteboard_frames=item.get('whiteboard_frames'),
                asr_transcript=item.get('asr_transcript', ''),
                generated_minutes=item.get('generated_minutes', ''),
                meeting_id=item.get('meeting_id', ''),
                language=item.get('language', 'auto'),
                metadata=item.get('metadata', {})
            )
            self.add_sample(sample)
    
    def save_to_file(self, file_path: str):
        """Save dataset to JSON file"""
        data = []
        for sample in self.samples:
            item = {
                'video_path': sample.video_path,
                'whiteboard_frames': sample.whiteboard_frames,
                'asr_transcript': sample.asr_transcript,
                'generated_minutes': sample.generated_minutes,
                'meeting_id': sample.meeting_id,
                'language': sample.language,
                'metadata': sample.metadata
            }
            data.append(item)
        
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    
    def get_sample(self, index: int) -> Optional[MeetingInput]:
        """Get a sample by index"""
        if 0 <= index < len(self.samples):
            return self.samples[index]
        return None
    
    def __len__(self) -> int:
        """Return the number of samples"""
        return len(self.samples)
    
    def __iter__(self):
        """Iterate over samples"""
        return iter(self.samples)