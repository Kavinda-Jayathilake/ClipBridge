package io.github.kavindajayathilake.clipbridge

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Surface
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import io.github.kavindajayathilake.clipbridge.theme.ClipBridgeTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            ClipBridgeTheme {
                Surface(Modifier.fillMaxSize()) {
                    // Not paired yet: the step-by-step guide. Paired: the home screen.
                    var paired by remember { mutableStateOf(Store.token(this) != null) }
                    if (paired) {
                        HomeScreen(onUnpaired = { paired = false })
                    } else {
                        OnboardingFlow(onPaired = { paired = true })
                    }
                }
            }
        }
    }
}
